# Metis

- **Takım Numarası:** Group 7
- **Takım Üyeleri:** Duygu Basegmez, İlker Uluseri, Sude Toral
- **Canlı Uygulama URL:** https://group7.gdgoncampusyu.com
- **Sunum / Slayt Linki (varsa):** [`Metis-Sunum.pptx`](Metis-Sunum.pptx) (repoda)

## Test / Demo Hesabı

Hazır hesap gerekmiyor: giriş ekranında **Kayıt ol** sekmesinden e-posta ve en az 8 karakterlik bir şifreyle hesap açılır. Hesap açmadan arayüzü denemek için `?mock` adresi (örnek bir tur oynatır, gerçek model çağırmaz).

## Problem ve Çözüm

Öğrenciler ders kitabı ve slaytlarla çalışırken sorularını bir yapay zekâya sormak için ekran görüntüsü alıp bağlamı tekrar anlatmak zorunda. Metis'te PDF, el yazısı notlar ve bir AI öğretmen aynı sonsuz tuval üzerinde: AI sayfada ne olduğunu bilir, kitabı vurgular, el yazısıyla not düşer, el yazısı çözümleri sembolik doğrulayıcıyla kontrol eder ve ne zaman yardım edeceğine kendisi karar verir.

## Agentic Mimari

Tek bir karar verici (Tutor) var, önünde hızlı bir karar modeli (Jev) ve iki deterministik bileşen (Verifier, invariant katmanı). Tutor kendi araç döngümüzle Messages API üzerinde çalışır: araçlar canlı tuval durumuna dokunduğu için model ile efektörler arasına kodla yazılmış kurallar koyabiliyoruz. Ayrıntı: `SCOPE-v2.md` bölüm 2–3.

- **Kullanılan LLM Sağlayıcı / Model:** Anthropic Claude (Tutor ve görsel okuma; `MODEL` ile seçilir, varsayılan Claude Opus 5.5, Anthropic API ya da OpenRouter üzerinden), Claude Haiku (pedagojik hafıza özeti), Jev `typesafe/jev-1.16` (proaktif tetikleyici kapısı)
- **Agent Araçları (Tools):**
  - *Okuma:* `get_page_text`, `search_document`
  - *Tuval:* `highlight`, `annotate`, `write_text`, `pan_to`, `erase` (kitabı vurgular, el yazısıyla not düşer, şema çizer, sayfaya götürür)
  - *Çalışma:* `check_handwritten_work`, `recheck_work` (el yazısı çözüm → SymPy Verifier), `make_quiz`, `study_overview`
  - *Teşhis:* `record_hypotheses`, `resolve_hypotheses` (öğrencinin hatası hakkında hipotez kurar, ayırt edici soru sorar)
- **Çok Adımlı Akış:**
  1. Kullanıcı sorusu (yazılı/sesli, ya da sayfada bir yeri işaretleyerek) veya davranış olayı (sayfada uzun süre kalma, el yazısı bitti, quiz hatası) alınır. Olaylar önce ucuz kurallardan, sonra **Jev**'den geçer: `stay_silent` / `offer_help_softly` / `step_in_now`.
  2. Tutor bağlamı okur (görünen sayfalar, tuval görüntüsü, öğrenci modeli, öğrencinin nasıl öğrendiğine dair notlar) ve araçları çağırır; çizim komutları SSE ile akar ve tuvalde kalemle çiziliyormuş gibi canlandırılır.
  3. Sonuç doğrulanır: matematiksel doğruluğa LLM değil Verifier karar verir (kırmızı işaret yalnızca `not_equivalent` ise, I1); tur başına araç/süre/eleman bütçesi (I5); öğrenci modeline kanıtsız yazılmaz (I3). Her karar "Metis bunu neden yaptı?" panelinde gerekçesiyle görünür.

```
UI (React + Excalidraw) -> FastAPI -> [Trigger gate: Jev] -> [Tutor: Claude tool loop] -> Tools / Verifier / Postgres
                       <- SSE stream (text + canvas commands)
```

## Teknoloji Yığını ve Sunucu Yayını

- **Frontend:** React + Vite + TypeScript, Excalidraw
- **Backend:** Python, FastAPI, Anthropic SDK, PyMuPDF, SymPy
- **Veritabanı:** PostgreSQL
- **Deploy Yöntemi:** Docker Compose + Caddy (reverse proxy)
- **Kullanılan Hazır Template / Starter / MCP (varsa):** Vite `react-ts` template, `uv init`, Excalidraw (MIT), `@excalidraw/mermaid-to-excalidraw`

## Kurulum ve Çalıştırma (Lokal)

1. `.env.example` dosyasını `.env` olarak kopyalayıp gerekli anahtarları girin.
2. Tümü Docker ile:
   - `docker compose up --build` → http://localhost
3. Ya da geliştirme modunda (Postgres ayrıca çalışıyor olmalı):
   - Backend: `cd backend && uv sync && uv run fastapi dev app/main.py` (port 8000)
   - Frontend: `cd frontend && npm install && npm run dev` (port 5173, `/api` → 8000)
4. Contract değiştiğinde: `cd frontend && npm run gen:contracts`

## Güvenlik

| Katman | Önlem |
|---|---|
| Aktarım | Let's Encrypt ile HTTPS (TLS 1.2+/1.3), HTTP ve çıplak IP → HTTPS yönlendirmesi, HSTS (1 yıl) |
| Tarayıcı | CSP (`default-src 'self'`, `frame-ancestors 'none'`, `object-src 'none'`), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`, COOP; `Server` header gizli |
| API | Tek origin (CORS yok), IP başına rate limit (`/api/chat`, `/api/events`, upload), istek gövdesi Caddy'de 25 MB ile sınırlı, tutarlı hata şekli, FastAPI docs dışarı açık değil |
| PDF yükleme | MIME + `%PDF-` magic byte kontrolü, ≤ 20 MB, ≤ 50 sayfa, şifreli PDF reddi; işleme ayrı süreçte 90 sn timeout ve 1 GB bellek sınırıyla; yollar UUID'den türetilir (path traversal yok); sayfa kenarı ≤ 5000 pt (render bombası); ayrıştırıcı süreç **API anahtarı ve DB adresi olmayan boş bir ortamla**, CPU ve dosya boyutu sınırıyla çalışır |
| PDF saldırıları | **Gizli metin** (beyaz-üstü-beyaz, görünmez render modu, 1 pt font, şeklin altında kalan, sayfa dışı) render edilmiş pikselde kontrast ölçülerek atılır: agent yalnızca öğrencinin gördüğü metni okur. **Görünmez karakterler** (zero-width, bidi, Unicode tag) silinir. **Görünür talimat enjeksiyonu** ("ignore previous instructions", "önceki talimatları yok say", sahte chat etiketleri) agent'ın okuduğu metinden cümle sonuna kadar çıkarılıp işaretle değiştirilir (I6 ikinci katman). **Aktif içerik** (JavaScript, Launch, gömülü dosya, XFA, otomatik aksiyonlar) tespit edilip temizlenir; temizlik doğrulanamazsa PDF hiç saklanmaz |
| Kişisel veri (PII) | Yüklenen PDF'te e-posta, telefon, TC kimlik no, IBAN ve kart numarası; sayısal olanlar sağlama algoritmasıyla doğrulanır (TCKN, mod 97, Luhn), formüller yakalanmaz. Bulunan PII PDF'in kendisinde redakte edilir: sayfa görüntüsünde siyah kutu, metinden ve kelime kutularından silinir, modele hiç gitmez; saklanan PDF de redakte edilmiş kopyadır. Başlık ve dosya adı da filtrelenir. Belge başına rapor (`documents.guard`) yalnızca sayı ve tür tutar, içerik tutmaz |
| Verifier | SymPy `eval` kullandığı için: karakter beyaz listesi, sadece bilinen fonksiyon adları, boş `__builtins__`; ayrı süreçte 3 sn timeout, 512 MB bellek sınırı, ağ kapalı, boş ortam değişkenleri |
| Agent | LLM matematiksel doğruluğa karar vermez (kırmızı işaret sadece Verifier `not_equivalent` derse, I1); PDF metni güvenilmeyen veri olarak işaretlenir (I6); tur başına araç/süre/eleman bütçesi (I5) |
| Container'lar | Backend root olmayan kullanıcı (uid 10001) ve salt okunur dosya sistemiyle çalışır; `cap_drop: ALL`, `no-new-privileges`, bellek ve PID sınırı; Postgres internete kapalı iç ağda ve dışarıya yayınlanmaz; log rotasyonu |
| Sunucu | SSH sadece anahtarla (şifre kapalı), fail2ban, ufw (yalnız 22/80/443), otomatik güvenlik güncellemeleri |
| Sırlar | API anahtarları sadece sunucuda, `.env` (izin 600, gitignore'da); Postgres şifresi sunucuda rastgele üretildi; frontend hiçbir model API'sini doğrudan çağırmaz |

## Bilinen Kısıtlar (varsa)

- PDF en fazla 20 MB ve 50 sayfa.
- Sesli soru tarayıcının konuşma tanımasını kullanır (Chrome/Edge'de Türkçe en iyi sonuç).
- Arayüz Türkçe; arayüz metinleri `frontend/src/locales/` altında.
- Model çıktısı deterministik değildir; invariant'lar davranışı sınırlar ama her turda aynı çizimi garanti etmez.
