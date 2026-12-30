# yzo205-llm-api

Qwen3-4B dil modelini HTTP API olarak sunan Flask servisi.
YZO 205 Operasyonel Yapay Zekâ dersi dönem projesi "Goktas" sohbet botunun arka ucudur.

Model, imajın içine gömülüdür (`Qwen/Qwen3-4B-GGUF`, 4 bitlik `Q4_K_M`). Konteyner açılırken internetten bir şey indirmez.
Model, llama.cpp (`llama-cpp-python`) ile yalnızca CPU üzerinde çalışır.

## Hızlı başlangıç

```bash
docker pull gostasirem/yzo205-llm-api:v6
docker run -d -p 8000:8000 --name llm-api gostasirem/yzo205-llm-api:v6
```

Model birkaç saniyede yüklenir. Hazır olup olmadığını görmek için:

```bash
curl http://localhost:8000/saglik
```

## Uç noktalar

| Yöntem | Yol | Girdi | Çıktı |
|---|---|---|---|
| GET | `/saglik` | - | `{"durum": "hazir", "model": "Qwen/Qwen3-4B-Q4_K_M", "bot": "Goktas"}` |
| POST | `/api/sor` | `{"soru": "...", "gecmis": [...]}` | `{"cevap": "...", "sure_sn": 4.2}` |

`gecmis` isteğe bağlıdır. Her eleman `{"rol": "user" | "assistant", "icerik": "metin"}` biçimindedir.
Modele en fazla son 6 mesaj gönderilir. Başka roller (örneğin `system`) güvenlik için yok sayılır.

Bot, Türkçe ve İngilizce konuşur. Sorunun dili otomatik bulunur ve modele o dilde cevap vermesi hatırlatılır.

## Örnekler

```bash
curl -X POST http://localhost:8000/api/sor \
  -H "Content-Type: application/json" \
  -d '{"soru": "Adın ne?"}'

curl -X POST http://localhost:8000/api/sor \
  -H "Content-Type: application/json" \
  -d '{"soru": "What is the capital of Japan?"}'
```

## Hata kodları

| Kod | Ne zaman |
|---|---|
| 400 | Gövde JSON değil, `soru` boş ya da 1000 karakterden uzun |
| 500 | Model cevap üretirken hata oluştu |

## Arayüzle birlikte kullanım

Arayüz imajı: `gostasirem/yzo205-chat-ui:v5`. İki konteyner aynı Docker ağında birbirini adıyla bulur:

```bash
docker network create yzo-net
docker run -d --name llm-api --network yzo-net --restart unless-stopped gostasirem/yzo205-llm-api:v6
docker run -d --name bot --network yzo-net -p 127.0.0.1:8501:8501 --restart unless-stopped gostasirem/yzo205-chat-ui:v5
```

## Ortam değişkenleri

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `BOT_ADI` | `Goktas` | Botun kendini tanıttığı ad |
| `MODEL_DOSYASI` | `/modeller/Qwen3-4B-Q4_K_M.gguf` | Kullanılacak GGUF dosyası. Başka bir dosya volume ile bağlanabilir. |
| `IS_PARCACIGI` | işlemci çekirdeği sayısı | llama.cpp'nin kullanacağı iş parçacığı sayısı |

## Teknik bilgiler

- Model: Qwen3-4B, GGUF `Q4_K_M` (~2,5 GB), düşünme modu kapalı
- Python 3.12, Flask 3.1.3, llama-cpp-python 0.3.38 (çok aşamalı derleme: derleyici son imajda yoktur)
- Üretim ayarları: sıcaklık 0.7, top_p 0.8, top_k 20 (Qwen3'ün önerdiği değerler), en fazla 200 yeni token, bağlam 4096 token
- Konteyner, yetkisiz bir kullanıcıyla (`uygulama`, uid 1000) çalışır
- HEALTHCHECK: `/saglik` her 30 sn'de bir yoklanır

## Ölçümler (AWS EC2 m7i-flex.large: 2 vCPU, 8 GiB)

Aynı soru setleriyle (12 Türkçe, 12 İngilizce, 10 genel kültür) ölçüldü. Puanlar anahtar kelimeye bakılarak otomatik verildi.

| Sürüm | Türkçe | İngilizce | Genel | Ort. süre | Bellek zirvesi |
|---|---|---|---|---|---|
| v5: Qwen3-1.7B (transformers) | 8/12 | 12/12 | 8/10 | 4,7–8,0 sn | ~3,9 GiB |
| **v6: Qwen3-4B Q4_K_M** | **10/12** | **12/12** | **8/10** | **3,8–5,6 sn** | **~3,4 GB** |
| Deneme: Qwen3-4B Q8_0 | 11/12 | 12/12 | 8/10 | 5,1–16,7 sn | ~6,6 GB |

8 bitlik sürüm yalnızca bir soru fazla bildiği hâlde iki kat bellek kullandığı ve daha yavaş olduğu için 4 bitlik sürüm seçildi.

## Bilinen sınırlamalar

- Flask'ın geliştirme sunucusu kullanılır. Aynı anda yalnızca bir soru işlenir, diğerleri sırada bekler.
- Model hatalı bilgi üretebilir; özellikle Türkçe coğrafya sorularında yanılabilir.

## Sürümler

| Etiket | Değişiklik |
|---|---|
| `v1` | Qwen2.5-0.5B-Instruct |
| `v2` | Qwen2.5-1.5B-Instruct, yeni sistem talimatı ve örnek konuşmalar |
| `v3` | Qwen3-1.7B, önerilen üretim ayarları |
| `v4` | Türkçe ve İngilizce konuşma |
| `v5` | Her soruya cevap dili hatırlatması |
| `v6` | Qwen3-4B (GGUF Q4_K_M), llama.cpp ile; daha doğru ve daha hızlı |
