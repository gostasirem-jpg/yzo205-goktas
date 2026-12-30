# yzo205-chat-ui

"Goktas" sohbet botunun Streamlit ile yazılmış web arayüzü.
YZO 205 Operasyonel Yapay Zekâ dersi dönem projesidir.

Arayüz modeli kendisi çalıştırmaz: soruları `gostasirem/yzo205-llm-api` imajındaki API'ye gönderir.

## Hızlı başlangıç

İki konteyner aynı Docker ağında birbirini adıyla bulur:

```bash
docker network create yzo-net
docker run -d --name llm-api --network yzo-net --restart unless-stopped gostasirem/yzo205-llm-api:v6
docker run -d --name bot --network yzo-net -p 127.0.0.1:8501:8501 --restart unless-stopped gostasirem/yzo205-chat-ui:v5
```

Arayüz: `http://localhost:8501`

## Özellikler

- Sohbet geçmişi: son 6 mesaj API'ye bağlam olarak gönderilir
- Model durumu paneli: API hazır değilse uyarı ve "Durumu yenile" düğmesi
- Son cevap süresi ve mesaj sayısı
- Türkçe ve İngilizce: soru hangi dilde sorulursa cevap o dilde gelir
- Sesli cevap (TTS): cevaplar sunucuda Piper ile seslendirilir ve tarayıcıda çalınır. Cevabın diline göre Türkçe ya da İngilizce ses seçilir.
  Ses sunucuda üretildiği için kullanıcının bilgisayarında ses paketi yüklü olması gerekmez.
  Yan paneldeki "Cevapları sesli oku" anahtarıyla kapatılabilir.
- "Yeni sohbet" düğmesi
- Siyah, gri ve beyaz tema

## Ortam değişkenleri

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `API_URL` | `http://llm-api:8000` | llm-api servisinin adresi |
| `SES_MODELI` | `/opt/sesler/tr_TR-dfki-medium.onnx` | Türkçe Piper sesi (imajın içinde) |
| `SES_MODELI_EN` | `/opt/sesler/en_US-ryan-medium.onnx` | İngilizce Piper sesi (imajın içinde) |

## 80 portundan yayınlama (Apache)

Projede arayüz yalnızca sunucunun içinden erişilebilir (`127.0.0.1:8501`) ve Apache, 80 portuna gelen istekleri ona iletir.
Streamlit canlı bağlantı için WebSocket kullandığı için `/_stcore/stream` yolu ayrıca yönlendirilmelidir:

```apache
ProxyPass        /_stcore/stream ws://127.0.0.1:8501/_stcore/stream
ProxyPassReverse /_stcore/stream ws://127.0.0.1:8501/_stcore/stream
ProxyPass        / http://127.0.0.1:8501/
ProxyPassReverse / http://127.0.0.1:8501/
```

Gerekli Apache modülleri: `proxy`, `proxy_http`, `proxy_wstunnel`.

## Teknik bilgiler

- Streamlit 1.68.0, Python 3.12, piper-tts 1.9.0 (GPL-3.0)
- Sesler: `tr_TR-dfki-medium` ve `en_US-ryan-medium` (rhasspy/piper-voices). İkisinin lisansı da CC BY-NC-SA 4.0
- Ölçülen seslendirme hızı (AWS EC2 m7i-flex.large): Türkçe 2,21 sn'lik ses 0,18 sn'de, İngilizce 1,9 sn'lik ses 0,15 sn'de üretildi
- Ölçülen bellek kullanımı: ~163 MiB
- Konteyner, yetkisiz bir kullanıcıyla (`uygulama`, uid 1000) çalışır
- HEALTHCHECK: `/_stcore/health` her 30 sn'de bir yoklanır
- API'den cevap için en fazla 180 sn beklenir

## Sürümler

| Etiket | Değişiklik |
|---|---|
| `v1` | İlk sürüm |
| `v2` | Yan paneldeki model adı API'den okunur |
| `v3` | Cevaplar sesli okunur (Piper TTS) |
| `v4` | Türkçe ve İngilizce arayüz; cevabın diline göre ses seçilir |
| `v5` | Açıklama metni güncellendi (cevaplar artık birkaç saniye sürüyor) |
