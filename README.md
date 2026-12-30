# Göktaş AI – YZO 205 LLM Deployment Projesi

**İrem Göktaş – 250563018**
YZO 205 Operasyonel Yapay Zekâ dersi dönem projesi.

Göktaş, Türkçe ve İngilizce konuşan bir sohbet botudur. Qwen3-4B dil modeli, YZO 205 dersinin konularında (Docker, AWS, model dağıtımı, kuantizasyon, LoRA) **LoRA yöntemiyle eğitildi**. Bot, AWS EC2 üzerinde Docker konteynerleriyle çalışır ve Apache ile 80 portundan yayınlanır. Cevaplar Türkçe ve İngilizce olarak sesli de okunur (TTS).

## Mimari

```
Tarayıcı ──HTTP:80──> Apache (reverse proxy) ──> chat-ui konteyneri (Streamlit, :8501)
                                                        │  http://llm-api:8000/api/sor
                                                        ▼
                                                 llm-api konteyneri (Flask + llama.cpp)
                                                 Qwen3-4B, LoRA ile eğitilmiş, 4 bit (Q4_K_M)
```

İki konteyner aynı Docker ağında (`yzo-net`) birbirini adıyla bulur. İkisi de `--restart unless-stopped` ile çalışır; SSH kapansa ya da sunucu yeniden açılsa bile sistem kendiliğinden ayağa kalkar.

## Bağlantılar

| Ne | Nerede |
|---|---|
| Model API imajı | https://hub.docker.com/r/gostasirem/yzo205-llm-api (`v7`) |
| Sohbet arayüzü imajı | https://hub.docker.com/r/gostasirem/yzo205-chat-ui (`v5`) |
| Eğitilmiş model (GGUF + LoRA ekleri) | https://huggingface.co/goktas-ai/Qwen3-4B-YZO205-GGUF |

## Klasörler

| Klasör | İçerik |
|---|---|
| `llm-api/` | Modeli HTTP API olarak sunan Flask servisi ve Dockerfile'ı (çok aşamalı derleme) |
| `chat-ui/` | Streamlit sohbet arayüzü; Piper ile Türkçe ve İngilizce seslendirme |
| `egitim/` | LoRA eğitim veri seti (514 soru-cevap), veri üreticisi ve Google Colab eğitim defteri |
| `olcum/` | Modelleri aynı soru setleriyle karşılaştıran ölçüm betiği |

## Eğitim (LoRA)

- **Temel model:** Qwen3-4B, Unsloth ile 4 bitte yüklendi (QLoRA)
- **Veri:** 514 Türkçe ve İngilizce soru-cevap (458 ders konusu, 56 genel bilgi)
- **Ayarlar:** r=16, 2 epoch, öğrenme oranı 1e-4. Eğitilen parametre: 4,06 milyarın 33 milyonu (%0,81)
- **Yer:** Google Colab, ücretsiz T4 GPU (~10 dk)
- **Denemeler:** 1. tur az öğrendi (kayıp ~1,4). 2. tur aşırı öğrendi (kayıp ~0,015) ve genel bilgisi bozuldu. 3. turda (bu ayarlar) ara nokta bulundu (kayıp ~0,75).

## Ölçüm (sunucuda, eğitimde kullanılmayan 59 soru)

| Set | v6 (eğitimsiz) | v7 (LoRA) |
|---|---|---|
| Türkçe (12) | 10 | 11 |
| İngilizce (12) | 12 | 12 |
| Genel kültür (10) | 8 | 10 |
| Konu – Türkçe (15) | 9 | 11 |
| Konu – İngilizce (10) | 8 | 7 |
| **Toplam (59)** | **47** | **51** |

Puanlar anahtar kelimeye bakılarak otomatik verildi. Bilinen sınırlama: Model bazı ayrıntıları hâlâ uydurabiliyor (örneğin kendi eğitim ayrıntıları ya da ses programının adı).

## Çalıştırma

```bash
docker network create yzo-net
docker run -d --name llm-api --network yzo-net --restart unless-stopped gostasirem/yzo205-llm-api:v7
docker run -d --name bot --network yzo-net -p 127.0.0.1:8501:8501 --restart unless-stopped gostasirem/yzo205-chat-ui:v5
```

Apache, 80 portuna gelen istekleri `127.0.0.1:8501`'e iletir (ayrıntı: `chat-ui/README.md`).
