# Metis

**Ders notunun üstünde, seninle aynı tuvalde çalışan bir AI öğretmen.**

- **Takım Numarası:** Group 7
- **Takım Üyeleri:** İlker Uluseri (frontend, tuval), Sude Toral (agent, backend), Duygu Başeğmez (veri, altyapı, doğrulayıcı, eval, deploy)
- **Canlı Uygulama URL:** https://group7.gdgoncampusyu.com
- **Sunum / Slayt Linki (varsa):** [`Metis-Sunum.pptx`](Metis-Sunum.pptx) (repoda)

## Test / Demo Hesabı

Hazır hesap gerekmiyor: giriş ekranında **Kayıt ol** sekmesinden e-posta ve en az 8 karakterlik bir şifreyle hesap açılır. Hesap açmadan arayüzü denemek için `?mock` adresi (örnek bir tur oynatır, gerçek model çağırmaz).

## Problem ve Çözüm

Öğrenci ders notuyla çalışırken bir yere takıldığında soruyu bir yapay zekâya sormak için ekran görüntüsü alıyor, bağlamı baştan anlatıyor ve gelen cevap notundan kopuk kalıyor. AI, öğrencinin kendi çözümünde nerede hata yaptığını da güvenilir biçimde söyleyemiyor.

**Metis**'te PDF, öğrencinin el yazısı (ya da klavyeyle yazdığı) notları ve AI öğretmen **aynı sonsuz tuvalde** duruyor. Metis sayfada ne olduğunu bilir: cevabı notun içinde gösterir (ilgili sayfaya gider, tanımı vurgular, kenara el yazısıyla not düşer), öğrencinin çözümünü **sembolik doğrulayıcıyla** satır satır kontrol eder ve hatalı satırı işaretler. Ne zaman yardım edeceğine de kendisi karar verir; öğrencinin neyi bildiğini kanıtlarıyla birlikte takip eder ve ona göre test sorar.

## Agentic Mimari

Metis tek bir prompt'tan metin döndürmez. Üç ayrı karar katmanı var: **ne zaman** yardım edileceğine karar veren bir tetikleyici kapı, **nasıl** yardım edileceğini araç çağırarak yürüten bir Tutor döngüsü ve AI'nın yanılmasının pahalı olduğu yerlerde (matematiksel doğruluk) son sözü söyleyen **deterministik doğrulayıcılar**.

- **Kullanılan LLM Sağlayıcı / Model:** Anthropic Claude (Tutor ve el yazısı okuma; canlıda Claude Sonnet 5.5, OpenRouter üzerinden; `ANTHROPIC_API_KEY` verilirse doğrudan Anthropic API). Tetikleyici kapıda Jev (`typesafe/jev-1.16`). Öğrencinin nasıl öğrendiğine dair kısa pedagojik hafıza özeti için Claude Haiku. Model `MODEL` ayarıyla seçilir. Matematik doğrulaması LLM değil, SymPy.
- **Agent Araçları (Tools, 13):**
  - *Belge:* `get_page_text`, `search_document` (belge haritası ile birlikte: her sayfanın başlık ve terimleri)
  - *Tuval:* `highlight`, `annotate` (not + ok, daire; PDF'teki bir resim ya da grafiğe de), `write_text` (el yazısı fontuyla), `pan_to`, `erase`
  - *Kontrol:* `check_handwritten_work` (satırları ayır → görsel okuma → SymPy doğrulayıcı), `recheck_work` (öğrenci "şunu yanlış okudun" derse)
  - *Öğrenme:* `make_quiz`, `record_hypotheses`, `resolve_hypotheses`, `study_overview`
- **Çok Adımlı Akış:**
  1. **Olay alınır.** Ya öğrenci tuvalde bir yeri işaretleyip soru sorar (sorma kutusu, sesli soru da olur), ya da davranış olayları gelir: aynı sayfada 30 sn takılı kalma, bir el yazısı bloğunu bitirme, basılı metnin altını çizip "?" koyma, test cevaplama. Her olayla birlikte görünen sayfaların metni, tuvaldeki elemanlar ve ekran görüntüsü gider.
  2. **Kapı karar verir.** Ucuz kurallar + bekleme süreleri + Jev: `stay_silent` / `offer_help_softly` (tuvalde "Açıklayayım mı?" teklifi) / `step_in_now`. Her karar gerekçesiyle **Karar günlüğüne** yazılır (arayüzde "Neden?" paneli).
  3. **Tutor araçlarla çalışır.** Claude araç döngüsü: belgeyi arar, doğru sayfaya gider, tanımı vurgular, kenara not yazar; çözümü kontrol eder ya da test kartı üretir. Komutlar SSE ile canlı akar ve tuvalde çizilir; metin sorma kutusuna gelir. Kendiliğinden yapılan yardımın içeriği kutuya değil tuvale yazılır.
  4. **Sonuç doğrulanır.** Kırmızı "hata" işareti yalnızca SymPy doğrulayıcı `not_equivalent` derse konabilir; LLM matematiksel doğruluğa karar veremez (I1). Test cevapları da doğrulanmış anahtarla puanlanır.
  5. **Öğrenci modeli güncellenir.** Her test cevabı ve kontrol bir kanıt olur; konu hakimiyeti Bayesian Knowledge Tracing ile güncellenir, hatanın olası nedenleri hipotez olarak tutulur ve sonraki kanıtlarla doğrulanır ya da elenir. "Konular" paneli bunu kanıtlarıyla gösterir; "ne çalışmalıyım?" sorusu buna dayanır.

```
 Öğrenci (Excalidraw tuvali, PDF sayfaları, el yazısı)
   │  soru / davranış olayı + görünen sayfalar + ekran görüntüsü
   ▼
 FastAPI ──► Tetikleyici kapı (kurallar, bekleme, Jev) ──► Karar günlüğü
   │                    │ step_in / teklif kabul
   ▼                    ▼
 Tutor: Claude araç döngüsü ──► Araçlar: belge · tuval · kontrol · test · öğrenci modeli
   │        ▲                        │
   │        └── Değişmezler (I1–I6), komut doğrulayıcı, tur bütçesi
   ▼                                 ▼
 SSE akışı (metin + tuval komutları)   SymPy doğrulayıcı · PostgreSQL (geçmiş, kararlar, BKT)
   │
   ▼
 Tuvalde çizim + sorma kutusu + test kartları + Neden? / Konular panelleri
```

**Güvenlik değişmezleri (kodda zorunlu):** I1 kırmızı işaret yalnızca doğrulayıcı derse · I2 hazır cevap yok, ipucu basamakları (konum → kavram → sonraki adım) · I3 öğrenci modeline kanıtsız yazma yok · I4 en fazla 60 sn'de 1 istenmemiş teklif, reddedilirse süre ikiye katlanır · I5 tur başına ≤ 12 araç çağrısı, 45 sn, 25 tuval elemanı · I6 PDF metni güvenilmeyen veri: içindeki talimatlar uygulanmaz.

**Ölçülen sonuçlar** (`cd backend && uv run python -m eval.run --update-readme` bu tabloyu yeniler):

<!-- EVAL:START -->
| Suite | Set | Result |
|---|---|---|
| Verifier (typed lines) | 27 solutions, 16 with a planted error | first-error localisation **100 %** · false red marks **0 %** · unverified lines 2 % · p50 9 ms |
| Check my work + ablation | – | skipped: hooks transcribe_lines / vision_only_first_error missing (B) |
| Trigger gate | – | skipped: hook trigger_decision missing (B) |
| Hint quality | – | skipped: hook generate_hint missing (B) |
<!-- EVAL:END -->

Belge haritası (10 sayfalık belge, başka sayfalar hakkında 5 soru): doğru sayfa 5/5, araç çağrısı 26 → 13; "bu not neyi kapsıyor?" sorusu 10 çağrı yerine 1 çağrıyla cevaplanıyor.

## Arayüz

- **Sonsuz tuval** (Excalidraw): PDF sayfaları kilitli görüntüler; kalem, fare, kalemle tablet ya da klavyeyle yazı.
- **Sorma kutusu** her yerde açılır (`Shift+Boşluk` ya da "Sor"): seçili işaretler soruya bağlanır. Metis başka sayfaya giderse kutu da gelir; "↩ Soruya dön" ile geri dönülür.
- **Test kartları** tuvalde kalır; yanlış cevabın yanına Metis el yazısıyla ipucu yazar.
- **Geçmiş**, **Neden?** (her kararın gerekçesi), **Konular** (hakimiyet, kanıtlar, olası hata nedenleri) yan panelleri.
- Arayüz Türkçe (`frontend/src/locales/tr.json`).

## Teknoloji Yığını ve Sunucu Yayını

- **Frontend:** React 19 + Vite + TypeScript, Excalidraw 0.18, zustand, i18next, KaTeX
- **Backend:** Python 3.12, FastAPI, Anthropic SDK, PyMuPDF, SymPy, SQLAlchemy (async)
- **Veritabanı:** PostgreSQL
- **Deploy Yöntemi:** Docker Compose + Caddy (reverse proxy, Let's Encrypt HTTPS), tek Linux sunucu
- **Kullanılan Hazır Template / Starter / MCP (varsa):** Vite `react-ts` template, `uv init`, Excalidraw (MIT), `@excalidraw/mermaid-to-excalidraw`, DejaVu Sans (matematik sembolleri için alt küme, lisansı `frontend/src/fonts/`). Geliştirmede Claude Code kullanıldı.
- **Backend ↔ frontend sözleşmesi:** `backend/app/contracts/models.py` (pydantic) tek kaynak; TypeScript tipleri ondan üretilir (`npm run gen:contracts`).

## Kurulum ve Çalıştırma (Lokal)

1. `.env.example` dosyasını `.env` olarak kopyalayıp gerekli anahtarları girin (`ANTHROPIC_API_KEY` ya da `OPENROUTER_API_KEY`; Jev için `JEV_API_KEY`).
2. Tümü Docker ile:
   - `docker compose up --build` → http://localhost
3. Ya da geliştirme modunda (Postgres ayrıca çalışıyor olmalı):
   - Backend: `cd backend && uv sync && uv run fastapi dev app/main.py` (port 8000)
   - Frontend: `cd frontend && npm install && npm run dev` (port 5173, `/api` → 8000)
4. Backend olmadan arayüzü denemek için: `npm run dev` ve http://localhost:5173/?mock (betikli sahte backend; canlı uygulamada kullanılmaz).
5. Testler: `cd backend && uv run pytest` · `cd frontend && npx tsc -b && npm run lint`
6. Contract değiştiğinde: `cd frontend && npm run gen:contracts`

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

- **Şekiller:** Metis PDF'teki resim ve grafikleri bulup gösterebilir, ama işaret kaba: şeklin tamamı ya da dokuzda biri (3×3 ızgara). Devre şeması gibi yeni şemaları kendisi çizemez.
- **Test kartları** tarayıcıda (localStorage) saklanır: başka bir cihazdan açınca görünmez. Öğrenci modeli ve sohbet geçmişi ise sunucuda.
- **Eval:** Doğrulayıcı ölçümleri tam; check-my-work, tetikleyici ve ipucu kalitesi setleri hazır ama son çalıştırmada model bağlantıları (hooks) eksik olduğu için atlandı.
- **Tuvaldeki matematik** düz metin olarak yazılır (√, ², ≠ gibi semboller destekli); kesir ve matris gibi LaTeX yapıları yalnızca sorma kutusunda görüntülenir.
- **Matematik kontrolü** cebirsel adımlar içindir; türev/integral gösterimi okunur ama "doğrulanamadı" (turuncu) olarak işaretlenir, asla kırmızı değil.
- En iyi deneyim masaüstü ya da kalemli tablette; arayüz şimdilik yalnızca Türkçe.
- PDF en fazla 20 MB ve 50 sayfa.
- Sesli soru tarayıcının konuşma tanımasını kullanır (Chrome/Edge'de Türkçe en iyi sonuç).
- Model çıktısı deterministik değildir; invariant'lar davranışı sınırlar ama her turda aynı çizimi garanti etmez.
