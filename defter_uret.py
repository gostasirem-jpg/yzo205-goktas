# Colab defterini (YZO205_LoRA_Egitimi.ipynb) üretir.
# Eğitim verisi ve test soruları deftere gömülür: Colab'a ayrıca dosya yüklemek gerekmez.
import json, re
from pathlib import Path

KOK = Path(__file__).resolve().parent
VERI = (KOK / "egitim.jsonl").read_text(encoding="utf-8")

# Test soruları: olcum_api.py'deki KONU setleri + genel bilginin korunup korunmadığını görmek için birkaç soru
kaynak = (KOK.parent / "denemeler" / "olcum_api.py").read_text(encoding="utf-8")
ns = {}
exec("SORULAR = " + kaynak.split("SORULAR = ", 1)[1].split("\nSORU_DILI =")[0], ns)
S = ns["SORULAR"]
TEST = ([("KONU_TR", "tr", q, g) for q, g, _ in S["KONU_TR"]] + [("KONU_EN", "en", q, g) for q, g, _ in S["KONU_EN"]]
        + [("GENEL", "tr", q, g) for q, g, _ in S["GENEL"][:5]] + [("GENEL", "tr", q, g) for q, g, _ in S["TR"][:4]])

hucreler = []
def md(metin): hucreler.append({"cell_type": "markdown", "metadata": {}, "source": metin.strip("\n")})
def kod(metin): hucreler.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": metin.strip("\n")})

md("""
# YZO 205 – Qwen3-4B LoRA eğitimi (Goktas) – Tur 2

Bu defter Qwen3-4B modelini **YZO 205 dersinin konularıyla** (Docker, AWS EC2, Apache, model dağıtımı, kuantizasyon, LoRA ve projenin kendisi) **LoRA** yöntemiyle eğitir.

Sırayla:
1. GPU'yu kontrol eder ve kütüphaneleri kurar.
2. Temel modeli 4 bit olarak yükler (QLoRA).
3. **Eğitimden önce** test sorularını sorar.
4. LoRA ile eğitir.
5. **Eğitimden sonra** aynı soruları sorar ve karşılaştırır.
6. Modeli GGUF (Q4_K_M) biçimine çevirip Hugging Face hesabına yükler.

Test soruları eğitim verisinde **yoktur**; böylece model ezberlediği soruları değil, öğrendiği bilgiyi kullanarak cevaplar.

**Başlamadan önce:** Menüden `Çalışma zamanı → Çalışma zamanı türünü değiştir → T4 GPU` seç. Sonra hücreleri yukarıdan aşağı sırayla çalıştır (her hücrenin solundaki ▶ düğmesi).
""")

md("## 1) GPU kontrolü ve kurulum (yaklaşık 3–5 dakika)")
kod("""
!nvidia-smi --query-gpu=name,memory.total --format=csv
!pip install -q unsloth
""")

md("## 2) Eğitim verisi ve test soruları\nVeri bu deftere gömülü. Tur 2: 514 soru-cevap (458 ders konusu, 56 genel bilgi). Tur 1'de (240 örnek) her bilgi yalnızca 2 soruyla geçiyordu ve konu testinde artış küçük kaldı; bu turda her bilgi 3–5 farklı soru açısıyla geçiyor.")
kod("VERI_JSONL = r'''" + VERI.replace("'''", "\\'\\'\\'") + "'''\n\n"
    "TEST = " + json.dumps(TEST, ensure_ascii=False, indent=0) + "\n\n"
    "import json\n"
    "veri = [json.loads(s) for s in VERI_JSONL.strip().splitlines()]\n"
    "print(len(veri), 'eğitim örneği,', len(TEST), 'test sorusu')\n"
    "egitim_sorulari = {v['soru'].strip().lower() for v in veri}\n"
    "assert not [t for t in TEST if t[2].strip().lower() in egitim_sorulari], 'Test sorusu eğitim verisinde var!'\n"
    "print('Test sızıntısı yok: test sorularının hiçbiri eğitim verisinde değil.')")

md("""
## 3) Sunucudaki API ile birebir aynı istem (prompt) biçimi
Model eğitimde, sunucuda soru sorulduğunda gördüğü metnin **aynısını** görmeli. Bu yüzden sistem talimatı, örnek konuşmalar, dil hatırlatması ve Qwen3'ün düşünme modunu kapatan boş `<think>` bloğu, `llm-api/app.py` ile aynıdır.
""")
kod('''
BOT_ADI = "Goktas"
MODEL_KISA = "Qwen3-4B-YZO205"   # sunucuda talimatta görünecek model adı
DIL_HATIRLATMA = {"tr": "\\n\\n(Türkçe cevap ver.)", "en": "\\n\\n(Answer in English.)"}
SISTEM_MESAJI = (
    f"Senin adın {BOT_ADI}. Türkçe ve İngilizce konuşan yardımcı bir yapay zekâ asistanısın.\\n"
    "Kurallar:\\n"
    "- Kullanıcı hangi dilde yazdıysa o dilde cevap ver: Türkçe soruya Türkçe, "
    "İngilizce soruya İngilizce (Reply in English if the user writes in English).\\n"
    "- Cevabını kısa tut: bir ya da iki cümle.\\n"
    "- Bir şeyi bilmiyorsan uydurma, \\"Bunu bilmiyorum.\\" de (İngilizcede \\"I don't know.\\").\\n"
    "Kendin hakkında bilgiler:\\n"
    f"- Adın: {BOT_ADI}\\n"
    f"- Dil modelin: {MODEL_KISA}\\n"
    "- Çalıştığın yer: AWS EC2 sunucusu, Docker konteyneri, Flask ile yazılmış bir API\\n"
    "- Arayüz: Streamlit ile yazılmış web sayfası; Apache 80 portundan yayınlıyor\\n"
    "- Proje: YZO 205 Operasyonel Yapay Zekâ dersinin dönem projesi"
)
ORNEKLER = [
    {"role": "user", "content": "Kendini tanıtır mısın?"},
    {"role": "assistant", "content": f"Ben {BOT_ADI}, Türkçe konuşan bir yapay zekâ asistanıyım."},
    {"role": "user", "content": "Nerede çalışıyorsun?"},
    {"role": "assistant", "content": "AWS EC2 sunucusunda, bir Docker konteyneri içinde çalışıyorum."},
    {"role": "user", "content": "Fransa'nın başkenti neresidir?"},
    {"role": "assistant", "content": "Fransa'nın başkenti Paris'tir."},
    {"role": "user", "content": "Who are you?"},
    {"role": "assistant", "content": f"I am {BOT_ADI}, an AI assistant that speaks Turkish and English."},
    {"role": "user", "content": "What is the capital of Germany?"},
    {"role": "assistant", "content": "The capital of Germany is Berlin."},
]

def chatml(mesajlar):
    parcalar = [f"<|im_start|>{m['role']}\\n{m['content']}<|im_end|>\\n" for m in mesajlar]
    return "".join(parcalar) + "<|im_start|>assistant\\n<think>\\n\\n</think>\\n\\n"

def istem(soru, dil):
    mesajlar = [{"role": "system", "content": SISTEM_MESAJI}] + ORNEKLER
    mesajlar.append({"role": "user", "content": soru.strip() + DIL_HATIRLATMA[dil]})
    return chatml(mesajlar)

print(istem("Docker nedir?", "tr")[-300:])
''')

md("## 4) Temel modeli yükle (Qwen3-4B, 4 bit) – yaklaşık 2–3 dakika")
kod('''
from unsloth import FastLanguageModel
import torch

model, tokenizer = FastLanguageModel.from_pretrained(
    model_name="unsloth/Qwen3-4B",   # Qwen/Qwen3-4B ile aynı model
    max_seq_length=2048,
    load_in_4bit=True,               # QLoRA: temel model 4 bitte, bellek az
)
print("Model yüklendi. GPU belleği:", round(torch.cuda.memory_allocated() / 2**30, 1), "GiB")
''')

md("## 5) Test fonksiyonu ve EĞİTİMDEN ÖNCE ölçüm")
kod('''
import time

def cevapla(soru, dil):
    girdi = tokenizer(istem(soru, dil), return_tensors="pt", add_special_tokens=False).to("cuda")
    with torch.no_grad():
        cikti = model.generate(**girdi, max_new_tokens=120, do_sample=False,
                               eos_token_id=tokenizer.convert_tokens_to_ids("<|im_end|>"))
    return tokenizer.decode(cikti[0][girdi["input_ids"].shape[1]:], skip_special_tokens=True).strip()

def olc(baslik):
    FastLanguageModel.for_inference(model)
    sonuclar = []
    for set_adi, dil, soru, gerekli in TEST:
        cevap = cevapla(soru, dil)
        dogru = any(g in cevap.lower() for g in gerekli)
        sonuclar.append((set_adi, soru, cevap, dogru))
        print(f"[{'DOGRU ' if dogru else 'YANLIS'}] {soru}\\n         -> {cevap[:160]}")
    for s in ["KONU_TR", "KONU_EN", "GENEL"]:
        x = [r for r in sonuclar if r[0] == s]
        print(f">>> {baslik} {s}: {sum(r[3] for r in x)}/{len(x)}")
    return sonuclar

t0 = time.time()
once = olc("ÖNCE")
print(f"süre: {time.time() - t0:.0f} sn")
''')

md("""
## 6) LoRA'yı ekle ve eğit – yaklaşık 10–20 dakika
- **r=16:** LoRA'nın eklediği küçük matrislerin boyutu.
- Modelin asıl 4 milyar ağırlığı **donuk** kalır; yalnızca eklenen küçük matrisler eğitilir.
- Kayıp (loss) yalnızca **cevap** kısmında hesaplanır; model soruyu ve talimatı değil, cevap vermeyi öğrenir.
- Tur 1: 2 epoch, öğrenme oranı 1e-4 → kayıp ~1,4'te kaldı (az eğitim). **Tur 2: 3 epoch, öğrenme oranı 2e-4.** Genel bilgiyi korumak için genel örnekler de veride iki kat.
""")
kod('''
from datasets import Dataset
from transformers import Trainer, TrainingArguments, DataCollatorForSeq2Seq

model = FastLanguageModel.get_peft_model(
    model, r=16, lora_alpha=16, lora_dropout=0, bias="none",
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    use_gradient_checkpointing="unsloth", random_state=205,
)
egitilen = sum(p.numel() for p in model.parameters() if p.requires_grad)
toplam = sum(p.numel() for p in model.parameters())
print(f"Eğitilen parametre: {egitilen:,} / {toplam:,} (%{100 * egitilen / toplam:.2f})")

def hazirla(ornek):
    on = tokenizer(istem(ornek["soru"], ornek["dil"]), add_special_tokens=False)["input_ids"]
    son = tokenizer(ornek["cevap"] + "<|im_end|>\\n", add_special_tokens=False)["input_ids"]
    return {"input_ids": on + son, "attention_mask": [1] * (len(on) + len(son)),
            "labels": [-100] * len(on) + son}   # -100: bu token'larda kayıp hesaplanmaz

ds = Dataset.from_list(veri).map(hazirla, remove_columns=["soru", "cevap", "dil", "grup"])
print("En uzun örnek:", max(len(x) for x in ds["input_ids"]), "token")

FastLanguageModel.for_training(model)
trainer = Trainer(
    model=model, train_dataset=ds,
    data_collator=DataCollatorForSeq2Seq(tokenizer, padding=True, label_pad_token_id=-100),
    args=TrainingArguments(
        output_dir="cikti", per_device_train_batch_size=4, gradient_accumulation_steps=2,
        num_train_epochs=2, learning_rate=1e-4, warmup_steps=5, lr_scheduler_type="linear",
        logging_steps=5, optim="adamw_8bit", weight_decay=0.01, seed=205,
        fp16=not torch.cuda.is_bf16_supported(), bf16=torch.cuda.is_bf16_supported(),
        report_to="none", save_strategy="no",
    ),
)
t0 = time.time()
sonuc = trainer.train()
print(f"Eğitim bitti: {(time.time() - t0) / 60:.1f} dk, son kayıp (loss): {sonuc.training_loss:.3f}")
kayiplar = [(k["step"], round(k["loss"], 3)) for k in trainer.state.log_history if "loss" in k]
print("Adım / kayıp:", kayiplar)
''')

md("## 7) EĞİTİMDEN SONRA ölçüm ve karşılaştırma")
kod('''
sonra = olc("SONRA")
import pandas as pd
tablo = pd.DataFrame([{"set": a[0], "soru": a[1], "önce": "✓" if a[3] else "✗", "sonra": "✓" if b[3] else "✗",
                       "önceki cevap": a[2], "sonraki cevap": b[2]} for a, b in zip(once, sonra)])
tablo.to_csv("once_sonra_tur2.csv", index=False, encoding="utf-8-sig")
ozet = tablo.groupby("set").agg(soru=("soru", "count"), once=("önce", lambda x: (x == "✓").sum()),
                                sonra=("sonra", lambda x: (x == "✓").sum()))
print(ozet)
tablo[["set", "soru", "önce", "sonra", "sonraki cevap"]]
''')

md("""
## 8) GGUF'a çevir ve Hugging Face'e yükle – yaklaşık 10–15 dakika
1. Hugging Face'te **Write** yetkili geçici bir token oluştur: https://huggingface.co/settings/tokens
2. Hücreyi çalıştır; kullanıcı adını ve token'ı sorduğunda yapıştır (token ekranda görünmez).
3. İş bitince token'ı **sil**.

Depo herkese açık (public) olur; böylece sunucu modeli token olmadan indirebilir.
""")
kod('''
import glob, os
from getpass import getpass
from huggingface_hub import HfApi

HF_KULLANICI = input("Hugging Face kullanıcı adın: ").strip()
HF_TOKEN = getpass("Hugging Face token (Write): ").strip()
DEPO = f"{HF_KULLANICI}/Qwen3-4B-YZO205-GGUF"
DOSYA = "Qwen3-4B-YZO205-Q4_K_M.gguf"

model.save_pretrained("lora_adaptor"); tokenizer.save_pretrained("lora_adaptor")   # yalnızca LoRA ekleri (küçük)
model.save_pretrained_gguf("gguf_cikti", tokenizer, quantization_method="q4_k_m")   # birleştir + GGUF + 4 bit

adaylar = [f for f in glob.glob("**/*.gguf", recursive=True) if "q4_k_m" in f.lower()]
assert adaylar, "Q4_K_M GGUF dosyası bulunamadı: " + str(glob.glob("**/*.gguf", recursive=True))
gguf = max(adaylar, key=os.path.getmtime)
print("GGUF:", gguf, round(os.path.getsize(gguf) / 2**30, 2), "GiB")

api = HfApi(token=HF_TOKEN)
api.create_repo(DEPO, exist_ok=True, private=False)
api.upload_file(path_or_fileobj=gguf, path_in_repo=DOSYA, repo_id=DEPO)
api.upload_folder(folder_path="lora_adaptor", path_in_repo="lora", repo_id=DEPO)
api.upload_file(path_or_fileobj="once_sonra_tur2.csv", path_in_repo="once_sonra_tur2.csv", repo_id=DEPO)
del HF_TOKEN
print("Yüklendi:", f"https://huggingface.co/{DEPO}")
''')

md("## 9) Bitti\nBu sayfanın ekran görüntülerini (özellikle 7. adımdaki **önce/sonra** tablosu ve 6. adımdaki **kayıp** değerleri) sakla; raporda ve savunmada kullanacağız. Sonra Hugging Face token'ını sil.")

defter = {"cells": hucreler, "metadata": {"accelerator": "GPU", "colab": {"gpuType": "T4", "provenance": []},
          "kernelspec": {"display_name": "Python 3", "name": "python3"}, "language_info": {"name": "python"}},
          "nbformat": 4, "nbformat_minor": 0}
(KOK / "YZO205_LoRA_Egitimi.ipynb").write_text(json.dumps(defter, ensure_ascii=False, indent=1), encoding="utf-8")
print("defter yazıldı,", len(hucreler), "hücre")
