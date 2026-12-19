# C'den ekibe notlar: contract farkları ve istekler

Ekibe iletilecek her şey **sadece bu dosyada**. Contract (`SCOPE-v2.md` §4) ile farklar ve her kişiden beklenenler burada; başka bir yeri okumaya gerek yok.
Bir maddeyi konuştuktan sonra ✅ koyalım.

## Durum özeti (C)
| Alan | Durum |
|---|---|
| PDF yükleme, sayfa PNG'leri, kelime kutuları, scene API | ✅ canlıda |
| Learner model (BKT, kanıt, hipotez) | ✅ |
| Verifier (SymPy sandbox) | ✅ canlıda |
| Eval runner + `GET /api/eval` | ✅ verifier ve check_my_work çalışıyor; hints hakemi artık OpenRouter ile de çalışıyor; trigger suite'i B'nin trigger gate'ini bekliyor (~16:00) |
| El yazısı seti | ✅ 27 sentetik görsel; gerçek örnekler bekleniyor |
| Deploy + güvenlik | ✅ https://group7.gdgoncampusyu.com |
| `ANTHROPIC_API_KEY` | ⏳ anahtar sorunu var, sunucuda henüz boş |
| README, demo PDF, yedek video | ⏳ |

- [x] **Branch `c/ingest-learner-verifier` main'e alındı** (`c/verifier-problem-docsource` de).

---

## PDF indir: üstündeki yazılarla birlikte (C, branch `c/pdf-export`) ⚠ A'nın dosyaları

Contract ve backend değişmedi, PDF tarayıcıda oluşturuluyor.
- [ ] **A, frontend:** Sağ üstte "PDF indir" butonu var (`Canvas.tsx` → `ExportPdfButton`, mantık `export/exportPdf.ts`). Her belge sayfası bir PDF sayfası: orijinal sayfa görüntüsü, öğrencinin mürekkebi ve Metis'in çizimleri. Her çizim en yakın sayfaya bağlanıyor (400 birime kadar). Dışarı taşan not varsa sayfa onu kapsayacak kadar büyüyor (40 birim boşlukla), yoksa orijinal ölçüde kalıyor. Hiçbir sayfaya yakın olmayan çizimler sondaki ek bir sayfaya gidiyor. 2x çözünürlük (sayfa PNG'leriyle aynı), JPEG %88. Butonda ilerleme gösteriliyor ("Hazırlanıyor… 3/12"). Metinler `export.*` altında.
- [ ] **Yeni bağımlılık:** `pdf-lib` (MIT). Sadece butona basınca yükleniyor.
- [ ] **Dahil olmayanlar:** soru kutuları ve quiz kartları (HTML katmanı, tuval öğesi değil). PDF'teki metin seçilemez, sayfalar görüntü olarak gömülü.
- Test: headless Chrome ile `?mock` üzerinde denendi. 2 sayfa + kenar notu + uzak çizim → 3 sayfalık PDF; 1. sayfa nota göre genişledi, 2. sayfa 595×842 kaldı.

---

## Sesli soru (Türkçe konuşmadan yazıya) (C, branch `c/voice-ask`) ⚠ A'nın dosyaları

Contract ve backend değişmedi. Ses metne tarayıcıda çevriliyor, sonra her zamanki `sendQuestion` → `POST /api/chat` akışıyla gidiyor.
- [ ] **A, frontend:** Soru kutusunda Gönder'in yanında mikrofon butonu var (`ask/speech.ts` + `AskBox.tsx`). Web Speech API kullanılıyor, `tr-TR`; dil `EXCALIDRAW_LANG[i18n.language]`'dan geliyor. Konuşurken metin kutuya canlı yazılıyor. 2 sn sessizlikte ya da butona tekrar basınca soru gönderiliyor. Esc kaydı iptal edip yazılanı geri getiriyor. Klavyeden yazmaya başlayınca mikrofon kapanıyor. Önceden yazılmış metin varsa konuşulanlar onun sonuna ekleniyor. Cevap gelirken buton kapalı. Firefox'ta API yok, buton hiç görünmüyor. Metinler `ask.voice.*` altında. **Kısayol:** Shift+Boşluk yazılı soru kutusu açar (eskisi gibi), ⌘+Shift+Boşluk (Windows/Linux'ta Ctrl+Shift+Boşluk) kutuyu açıp hemen dinlemeye başlar; kutunun içindeyken aynı kısayol mikrofonu açar/kapatır. Store'a `voiceId`, `placingVoice`, `takeVoice` eklendi (`ask/threads.ts`).
- [ ] **Deploy:** `deploy/Caddyfile` → `Permissions-Policy` içinde `microphone=()` → `microphone=(self)` oldu. Bu değişmeden canlıda mikrofon izni hiç istenmiyor. Caddyfile web imajına gömülü, `deploy.sh` ile gidiyor.
- [ ] **Gizlilik (pitch için):** Chrome ve Edge sesi tanıma için Google/Microsoft sunucularına gönderiyor (Safari cihazda ya da Apple'da işliyor). Bizim sunucumuza ses gitmiyor, sadece çıkan metin gidiyor. Jüri sorarsa bunu söyleyelim.

---

## Hesaplar: giriş / kayıt (C, branch `c/auth`) ⚠ herkesi etkiler

- [ ] **Artık her API çağrısı oturum istiyor.** `health`, `eval` ve `auth/*` dışındaki tüm route'lar `metis_session` çerezi olmadan **401** döner. Bir belge (path, query ya da body'deki `doc_id`) çağıranın değilse **404** döner. Uygulama, ilk girişten sonra belgeyi sahibine bağlar.
- [ ] **Endpoint'ler:** `POST /api/auth/signup`, `POST /api/auth/login` (`AuthRequest {email, password}` → `User {id, email}` + çerez), `POST /api/auth/logout` (204), `GET /api/auth/me` (`User` ya da 401). Hatalar: 401 yanlış bilgi (hesap var mı yok mu belli etmez), 409 e-posta kayıtlı, 422 kural dışı (e-posta, şifre 8–128), 429 rate limit (login 10/dk, signup 5/10 dk).
- [ ] **Doğrulama:** E-posta `email-validator` ile (RFC sözdizimi, alan adı kuralları, IDN, 64/254 sınırı; DNS sorgusu yok), küçük harfe çevrilip saklanır. Şifre NIST SP 800-63B'ye göre: 8–128 karakter, NFKC normalizasyonu, bileşim kuralı yok; yaygın şifre listesi (`app/auth/common_passwords.txt`), `aaaaaaaa` / `12345678` gibi tekrar ve diziler, e-postayı içeren şifreler ve sadece boşluk reddedilir.
- [ ] **Kaba kuvvet:** IP başına (login 10/dk, signup 5/10 dk) ve hesap başına (aynı e-postaya 15 dk'da 10 hatalı deneme → 429 + `Retry-After`). Aynı anda en fazla 4 argon2 hesabı (bellek koruması).
- [ ] **Güvenlik:** argon2id şifre hash'i; çerez `__Host-metis_session`, HttpOnly + Secure + SameSite=Lax, 7 gün; yeniden girişte önceki oturum da silinir; giriş/kayıt/çıkış olayları loglanır (sadece user id ve IP); DB'de token değil sha256 özeti; her girişte yeni token; logout sunucuda oturumu siler; başka siteden gelen POST/PUT/DELETE 403 (`app/csrf.py`); sayfa PNG'leri `Cache-Control: private`.
- [ ] **B (Sude), contract:** `contracts/models.py`'ye `AuthRequest` ve `User` eklendi (C yazdı, Duygu'nun isteğiyle), `npm run gen:contracts` ile `contracts.ts` güncellendi (sadece ekleme). `chat`, `events`, `stream`, `decisions` route'larına `current_user` + `DocAccess.require` eklendi. **Testler:** `conftest.py` her teste otomatik olarak giriş yapmış bir kullanıcı ve "her belgeye erişim" veriyor; gerçek kontrolü isteyen test `@pytest.mark.real_auth` kullanır. Yeni route yazarsan `doc_id` için `access.require(user, doc_id)` çağırmayı unutma.
- [ ] **A, frontend:** Açılışta `GET /api/auth/me`; oturum yoksa `AuthScreen` (giriş/kayıt sekmeleri). Eski `App` içeriği `Workspace` adıyla aynı kaldı. Herhangi bir 401'de giriş ekranı açılır ve stream kapanır; tekrar girişte sayfa yenilenir. Çıkış butonu belge listesinin sağ üstünde. Mock modu (`?mock`) etkilenmez.
- [ ] **Yerel geliştirme:** Vite proxy `Origin`'i siliyor (yoksa same-origin kontrolü takılır). Çerez `Secure`; Chrome ve Firefox localhost'ta kabul ediyor, Safari'de sorun olursa backend'i `COOKIE_SECURE=false` ile çalıştır. Sunucuda bu ayar **asla** değiştirilmez.
- [ ] **Deploy sonrası:** Eski belgelerin sahibi yok, kimseye görünmezler (açılışta `owner_id` sütunu otomatik ekleniyor). Jüri öncesi DB temizliği zaten planlı.
- Test: `uv run pytest` (DB'siz, 89 test). Uçtan uca 8 test gerçek Postgres ister: `createdb metis_test && TEST_DATABASE_URL=postgresql+psycopg://$USER@localhost/metis_test uv run pytest tests/test_auth_db.py`.

---

## Basılı metin üstündeki işaretler soru sayılıyor (C, branch `c/marked-passage`) ⚠ Sude'nin dosyaları

Sorun (canlıda görüldü): öğrenci "Örnek 1" satırının altını çizip yanına "?" koydu. Bu 3 vuruş `handwriting_block_done` → "3 satırlık el yazısı" sayıldı, Jev %96 ile `check_handwritten_work` seçti, Tutor işaretleri çözüm gibi okumaya çalıştı ve turuncu "doğrulanmadı" koydu.
- [ ] **`trigger.py` (B):** kapı artık bloğun vuruşlarını sayfanın kelime kutularıyla karşılaştırıyor (`classify_ink`, model yok, sadece geometri):
  - vuruşların bir kısmı basılı metnin üstünde + metnin dışında en fazla 3 küçük vuruş ("?" = kıvrım + nokta) → **soru**: `step_in_now`, yeni help_kind `explain_marked_passage`. Öğrenci kendisi sorduğu için I4 cooldown'u uygulanmaz. Hedef metni (`marked_goal`) işaretlenen satırları `<document>` içinde (I6) taşır ve "check_handwritten_work çağırma, adım adım açıkla" der.
  - vuruşların hepsi metnin üstünde (sadece altını çizme/daire) → **işaretleme**: sadece yumuşak teklif ("İşaretlediğin kısmı açıklayayım mı?"), I4 geçerli.
  - mürekkep boş alanda → eskisi gibi check-my-work.
  - Alt çizgi, üstündeki ya da içinden geçtiği **tek** satırı, sadece kapsadığı kelimelerle işaretler; daire/kutu içine aldığı kelimeleri.
  - Karar `precheck`'te, yani Jev'den önce ve deterministik. Karar kaydındaki state'te `event.ink` ve `event.marked_words` var.
- [ ] **`check.py` (B):** hiçbir satır matematik olarak okunamazsa araç modele "bu muhtemelen çözüm değil, unverified işareti koyma; metin üstündeyse o kısmı açıkla, değilse ne demek istediğini sor" diyor (ikinci savunma hattı).
- [ ] **Eval:** `trigger_scenarios.json`'a "altını çiz + ?" senaryosu eklenebilir; eklemedim.
- Test: `uv run pytest tests/test_trigger.py` (4 yeni test).

---

## Yükleme koruması: PII ve PDF saldırıları (C, branch `c/pdf-guard`)

Contract değişmedi. Her şey ingest'te, worker sürecinde (`app/ingest/guard.py`, `app/ingest/worker.py`).
- [ ] **B (Sude), sayfa metni biçimi:** `pages.text` artık `get_text("text")` değil, korumadan geçen kelimelerden yeniden kuruluyor. Satırlar `\n`, bloklar boş satırla ayrılıyor. Metinde iki işaret görebilirsin: `[kişisel bilgi gizlendi]` ve `[Metis: belgede yapay zekâya yönelik talimat gibi görünen metin vardı, okunmadı]`. Bunlar `pages.words` içinde yok, yani highlight hedefi olamazlar. İstersen prompt'a bir cümle eklenebilir ("işaretleri öğrenciye aynen söyleyebilirsin").
- [ ] **Gizli metin atılıyor:** kontrastı olmayan ya da 3 pt'den alçak kelimeler (beyaz-üstü-beyaz, render mode 3, şeklin altında kalan) `text` ve `words`'e girmez. Gerçek slaytlarda denendi: 19 sayfalık bir derste bir şeklin altında kalan 5 kelime ve 8 başıboş nokta atıldı, başka bir şey değil.
- [ ] **PII:** e-posta, telefon (0/+90 önekli ya da +ülke kodlu), TCKN (sağlama), IBAN (mod 97), kart (Luhn). Bulunan PII PNG'de siyah kutu, metinden ve kelimelerden silinir. İsimler yakalanmıyor (NER yok, bilerek). Taranmış (metin katmanı olmayan) PDF'teki PII de yakalanmaz.
- [ ] **Saklanan PDF** artık temizlenmiş kopya (PII redakte, JavaScript/gömülü dosya/aksiyonlar silinmiş). Temizlik doğrulanamazsa `source.pdf` hiç saklanmaz; hiçbir kod onu okumuyor.
- [ ] **Yeni sütun `documents.guard` (jsonb):** `{pii: {email: 2, ...}, hidden_words, invisible_chars, injection_passages, active_content: [...], sanitized_pdf}`. Açılışta `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` ile ekleniyor. Frontend'de göstermek istersek `Document`'e bir alan gerekir (contract değişikliği, henüz yapılmadı).
- [ ] **Worker ortamı:** ayrıştırıcı süreç artık sadece `PATH`, `LANG`, `HOME` ile başlıyor; API anahtarları ve `DATABASE_URL` ona geçmiyor. CPU 120 sn, tek dosya 200 MB sınırı eklendi; 5000 pt'den büyük sayfa → 413.
- Test: `uv run pytest tests/test_ingest_guard.py` (46 test, DB'siz, gerçek PDF'ler üretip worker'ı çalıştırır).

---

## B (Sude): agent core

### Contract farkları (C tarafı kararlaştırdı, B'nin onayı gerekiyor)
- [x] **Learner ve verifier fonksiyonları `async`.** (Sude onayladı) İmzalar §4.6.1 / §4.8 ile aynı, sadece `await` ile çağrılıyor.
  ```python
  from app import learner
  from app.verifier import verify_steps
  topic_id = await learner.upsert_topic(doc_id, "Eigenvalues", [12])
  res = await verify_steps(["2x + 3 = 7", "2x = 4", "x = 3"], "equation")
  ```
  Sebep: DB async SQLAlchemy, verifier ayrı süreçte çalışıyor. Sync olsaydı event loop'u bloklardı.
- [x] **Verifier numaralandırması 1-based** (Sude onayladı) (§4.8 bunu belirtmiyordu).
  - `transitions[k].i = i` → "satır i, bir önceki satırla karşılaştırıldı" (i = 2..n)
  - `first_error_line` (eski adı `first_error_idx`, merge sırasında yeniden adlandırıldı) → ilk `not_equivalent` satırın 1-based numarası, yoksa `None`
  - Check-my-work'teki satır numaralarıyla (1..n) aynı, yani `annotate` doğrudan bu numaranın rect'ini hedefleyebilir.
- [ ] **Yeni fonksiyon (ekleme):** `await learner.set_hypothesis_status(hypothesis_id, "confirmed" | "rejected", evidence_id)`
  Diagnostic soru cevaplandıktan sonra hipotezi kapatmak için. I3 gereği evidence zorunlu.
- [ ] **Yardımcı fonksiyon (ekleme):** `await learner.topic_evidence(topic_id)` bir konunun son kanıtlarını döner. "Ne çalışmalıyım?" cevabında kanıt göstermek için.
- [ ] **Hatalar:** hatalı girdi `learner.LearnerError` (ValueError) fırlatır. Mesajını modele tool hatası olarak dönebilirsin. Kanıtsız yazma (I3) da bu hatayı verir.
- [x] **`problem` parametresi eklendi ve check-my-work'e bağlandı** (Sude gerçek Verifier ile denedi; model sayfadaki soruyu verirse 1. satır da kontrol ediliyor) (branch `c/verifier-problem-docsource`): `verify_steps(lines, kind, problem=None)`. Problem verilirse `i = 1` = problem → 1. satır. Problemdeki talimat sözcükleri ("Çöz:", "Solve", "Find x if") parser'a gitmez, yani 1. satır asla bu yüzden kırmızı olmaz. `unparsed` adımlarda `method = None`.
- [x] **Okunamayan satırdan sonraki adım:** en son okunabilen satırla karşılaştırılır; `equivalent` dönebilir ama asla `not_equivalent` dönmez (`unparsed`'a çevrilir). Bu davranış kalıyor; SCOPE §4.8 metnini Sude düzeltti.
- [ ] **`verify_steps` asla exception fırlatmaz.** Timeout (3 sn) veya çökme olursa ilgili adımlar `unparsed` döner. Atlanan (okunamayan) bir satırdan sonraki satır asla `not_equivalent` olmaz (I1 güvencesi).

- [x] **Tablo sahipliği SCOPE §4.9'daki gibi:** Postgres altyapısı ve `documents`, `pages`, `scenes`, `topics`, `mastery`, `evidence`, `hypotheses` C'nin; `messages`, `decision_log`, `quizzes`, `quiz_attempts` B'nin. B bunları `Base`'e kaydedip `main.py`'ye tek satırlık bir import ekler (`_ingest_tables` gibi). Migration gerekmiyor.
- [x] **Yeni `checks` tablosu (B'nin), C onayladı:** `checks (id, document_id, page, line_rects jsonb, transcription jsonb, line_status jsonb, problem, created_at)`. **C yazdı (Duygu'nun isteğiyle, Sude'nin dosyası):** `app/agent/checks.py` içinde `CheckRow` + `PgCheckRegistry` (bellek önbelleği + Postgres); `runtime.py` bunu kullanıyor, `main.py`'ye `_check_tables` import'u eklendi, SCOPE §4.9'a satır eklendi. `CheckRegistry.add/get` artık **async** (`await checks.get(...)`); testler bellekteki `CheckRegistry` ile DB'siz çalışıyor. DB yazımı başarısız olursa loglanır, check o süreçte yine çalışır. **Sude: kendi branch'inde aynı işi yapıyorsan bırak, bunu al.** Check kanıtında `ref_id = check_id` (`evidence.ref_id` String(100); `chk-xxxxxxxx` biçimi sığıyor).
- [ ] **Yeni fonksiyon (ekleme):** `await learner.learner_brief(doc_id) -> str`. Her turda bağlama koymak için kısa bir metin: en zayıf 5 konu (mastery %, gözlem sayısı, sayfa) ve konu başına en olası 2 **açık** hipotez. ~300 token altında kalır. `learner_summary` (LearnerModel) aynı kalıyor; format değişirse C haber verir. Saf formatlayıcı `learner.format_brief(model)` da export ediliyor.
  ```
  Learner (weakest first):
  - Özdeğerler p.12: mastery 18% (3 obs)
    · suspect (70%): karakteristik polinomda işaret hatası
  ```
- [ ] **Learner API kullanımı (B):** check ve quiz sonuçları için `record_evidence(topic_id, kind="check"|"quiz", ref_id=check_id|attempt_id, correct=...)`, ardından `update_mastery(topic_id, correct)`. `record_evidence` mastery'yi kendisi güncellemez.

- [x] **`messages` ve `decision_log` artık Postgres'te** (C yazdı, Duygu'nun isteğiyle; deploy'lar sohbeti ve "Neden?" panelini siliyordu). Yeni dosya `app/agent/pg_stores.py`: `PgConversationStore` ve `PgDecisionLog` senin sınıflarının alt sınıfları, API aynı (sync `append`/`record`). Yazma arka planda; belgenin ilk kullanımında `await load(doc_id)` satırları geri okuyor. Senin dosyalarındaki değişiklik: base sınıflara no-op `async load`, `Tutor.run` başında `await self.history.load(...)`, `/decisions` endpoint'inde `await decisions.load(...)`, `runtime.py`'de iki satır. `messages.content` **json** (jsonb değil, anahtar sırası korunuyor, geçmiş byte byte aynı geliyor). Testler bellekteki sınıflarla DB'siz çalışıyor.
- [ ] **`quizzes` / `quiz_attempts`:** quiz özelliği henüz yok, tablo da eklenmedi. Quiz'i yazarsan tabloları aynı yöntemle eklersin.

### Kullanabileceğin hazır şeyler
- [x] **Agent, B'nin `DbDocumentSource`'unu kullanıyor** (`app/tools/doc_source.py`), `PgDocumentSource`'u değil. Merge sırasında `runtime.py`'de çakıştı; Sude kendi sürümünü korudu, çünkü o sürümde `search_pages` var ve kelimeleri `canvas_words` ile tuval koordinatına çeviriyor. Agent yüklenen PDF'i bu yolla okuyor. `app/ingest/doc_source.py` kullanılmıyordu, C sildi.
- [x] **`test_chat_api` artık DB istemiyor** (Sude: testler lifespan olmadan çalışıyor). DB'siz 69/69 geçiyor.
- [x] `app.ingest.service.canvas_words(page_row)` PDF koordinatlarını tuval koordinatına çeviren tek ortak fonksiyon. Anchor-text → rect için bunu kullan, PDF hesabını tekrar yazma.
- [ ] `app.ingest.service.get_pages(session, doc_id)`, `page_rect(page)` da hazır.
- [ ] `pages.tsv` (Postgres `simple` tsvector) `search_document` için hazır: `where tsv @@ plainto_tsquery('simple', :q)`.

### `main.py` (ortak dosya) değişiklikleri
- [ ] `lifespan` eklendi: açılışta `Base.metadata.create_all` (migration yok) ve verifier ısınması. **Kendi tablolarını `Base`'e kaydedip modülü `main.py`'de import etmen yeterli** (bkz. `_ingest_tables` satırı).
- [ ] `RateLimitMiddleware`: IP başına `/api/chat` 20/dk, `/api/events` 120/dk, `/api/quizzes/*` 60/dk, upload 10/10 dk. Demo sırasında takılırsa `app/ratelimit.py` içindeki `LIMITS`.
- [x] FastAPI'nin 422 doğrulama hataları da `{"error": {...}}` şeklinde dönüyor. (Sude onayladı)

### Eval hook'ları (B'den istek)
`backend/app/agent/eval_hooks.py` dosyasında şu async fonksiyonlar (hepsi opsiyonel, imzalar `backend/eval/hooks.py` içinde):
- [x] `transcribe_lines(image_png, n_lines) -> list[str]`: check-my-work'ün vision transkripsiyonu
- [x] `vision_only_first_error(image_png, n_lines) -> int | None`: ablation, verifier olmadan sadece vision
- [ ] (~16:00, trigger gate ile) `trigger_decision(state) -> {intervention, help_kind, latency_ms, source}`
- [ ] (~16:00, trigger gate ile) `tutor_decision(state) -> {intervention, help_kind, latency_ms, source}`: sadece Tutor'la aynı karar, gecikme karşılaştırması için
- [x] `generate_hint(sample, verify_result) -> str`

- [x] **hints suite'inin hakemi `make_client()` ile kuruluyor** (C): `ANTHROPIC_API_KEY` ya da `OPENROUTER_API_KEY` ile çalışıyor. Server-side fallback beta'sı sadece doğrudan Anthropic key'iyle gönderiliyor. (Okul Wi-Fi'ında openrouter.ai engelli, uçtan uca hotspot'tan denenecek.)
- [ ] **Sonuç:** 27 sentetik görselde vision+Verifier ve sadece-vision ikisi de %100. Görseller çok temiz, hatalar çok basit; karşılaştırmanın anlamlı olması için gerçek el yazısı ve daha ince hatalar (işaret hatası, kare alma) gerekiyor (bkz. Ekip bölümü).

### Contract'a eklenmesi gereken (sadece B `app/contracts/` düzenleyebilir)
- [ ] **Yeni endpoint `GET /api/eval`** → `{ts: str, table_md: str, results: dict}`. Kod hazır (`app/api/eval.py`). §4.3 listesine eklenmeli, istersen `EvalReport` modeli olarak `contracts/models.py`'ye konup TS tipine export edilebilir.

### Diğer
- [ ] **API anahtarı şu an yok/sorunlu.** Anahtar boşken agent çökmemeli: `/api/chat` 202 dönebilir ama stream'e anlaşılır bir `error` olayı gitmeli ("AI şu an kullanılamıyor"). **Sahte/sabit AI cevabı koyma**: kurallar bunu puan kaybı sayıyor. Anahtar gelince sadece sunucudaki `.env` doldurulup `docker compose up -d backend` yapılacak, kod değişmeyecek.
- [ ] **Eval hook'larını test edebilirsin:** `backend/eval/data/handwritten/syn-*.png` altında 27 sentetik el yazısı görseli var. `transcribe_lines` yazınca `cd backend && uv run python -m eval.run --suite check_my_work` ile hemen dene.
- [ ] **`.env` anahtar adı uyuşmuyor:** `.env` dosyasında `LLM_API_KEY` var, `config.py` ise `ANTHROPIC_API_KEY` okuyor. Sponsor anahtarı farklı bir base URL istiyorsa o da `config.py`'ye eklenmeli.

---

## A: frontend

- [ ] **`/eval` sayfası:** `GET /api/eval` → `{ts, table_md, results}`. `table_md` hazır bir Markdown tablo, doğrudan render edilebilir. Henüz eval koşmadıysa 404 döner.
- [ ] **Scene:** `PUT /scene` elementleri olduğu gibi saklar (PDF sayfa elementleri dahil, filtreleme yok). Sayfa görsellerinin `files`/dataURL'leri Scene'e girmez; yüklemede `image_url`'den tekrar çekilir. Body sınırı 15 MB.
- [ ] **Sayfa PNG'leri** 2× (144 DPI) render ediliyor, `width × height` (PDF point) boyutunda gösterilmeli. 1 gün cache header'ı var.
- [ ] **Upload hataları:** 400 (PDF değil), 413 (20 MB veya 50 sayfa üstü), 422 (okunamayan / şifreli PDF), 429 (rate limit). Hepsi `{"error": {"code", "message"}}` şeklinde.
- [ ] **Zaman damgaları** ISO 8601 ve UTC (`+00:00`).

---

## Ekip (herkes)

- [ ] **Gerçek el yazısı örnekleri:** Uçtan uca suite şimdilik 27 **sentetik** görselle (el yazısı fontları) çalışıyor, ama bunlar gerçek el yazısından daha düzgün ve tabloda ayrı satırda raporlanıyor. Slayttaki asıl sayı için herkes birkaç gerçek çözüm yazsın (hedef toplam 15 hatalı + 5 doğru). Talimat: `backend/eval/data/handwritten/README.md`.
- [ ] **Trigger senaryolarının etiketlerini gözden geçirin:** `backend/eval/data/trigger_scenarios.json`. 20 senaryoyu ben taslak olarak etiketledim, plan ekibin etiketlemesini istiyor.
- [ ] **Verifier skoru (%100 / %0 yanlış kırmızı) yalnız başına sunulmasın:** o set verifier'ı yazarken hazırlandı. Slayttaki asıl sayı, el yazısı setinde "vision + Verifier" ile "sadece vision" karşılaştırması.

---

## Deploy ve güvenlik (C)

**Canlı:** https://group7.gdgoncampusyu.com · **Teslim 20:00** (organizasyon saati güncelledi).

### Sunucuya erişim (herkes)
- **SSH sadece anahtarla çalışır, şifreyle giriş kapalı.** Bağlanmak isteyen:
  1. `ssh-keygen -t ed25519 -C "isim-metis"`
  2. `cat ~/.ssh/id_ed25519.pub` çıktısındaki **tek satırı** Duygu'ya gönderir (`.pub` olmayan dosya asla paylaşılmaz).
  3. Duygu ekler: `ssh root@group7.gdgoncampusyu.com "echo 'SATIR' >> ~/.ssh/authorized_keys"`
- **Okul Wi-Fi'ı SSH'ı ve siteyi engelliyor:** mobil veri / hotspot kullanın.
- [ ] A'nın anahtarı eklendi
- [ ] B'nin anahtarı eklendi

### Deploy
- `./deploy/deploy.sh` → dosyaları kopyalar, yeniden build eder, health check yapar. (SSH anahtarı gerekir.)
- Loglar: `ssh root@group7.gdgoncampusyu.com "cd /opt/metis && docker compose logs --tail 100 backend"`
- [ ] **Sponsor anahtarı gelene kadar OpenRouter** (Sude'nin önerisi, kod değişmez): sunucudaki `.env`'e `OPENROUTER_API_KEY=...` ve `MODEL=anthropic/claude-haiku-5.5`. Bunun işe yaraması için main'in canlıya alınmış olması gerekir.
- [ ] **Sponsor anahtarı (`LLM_API_KEY`) hangi base URL'i istiyor?** Organizasyona sorulacak (Duygu), cevabı Sude `config.py`'ye ekleyecek.
- [ ] **ANTHROPIC_API_KEY sunucudaki `.env`'e eklenecek** (Duygu): `ssh root@group7.gdgoncampusyu.com`, sonra `nano /opt/metis/.env`, sonra `cd /opt/metis && docker compose up -d backend`. Anahtar repoya/chat'e yazılmaz.

### Güvenlik kararları (SCOPE'tan farklı olanlar)
- [ ] **HTTP yedeği yerine HTTPS zorunlu** (SCOPE §6 HTTP yedeği öneriyordu). Jüride güvenlik uzmanı olduğu için HTTP → HTTPS yönlendirmesi + HSTS var. **Acil durum** (sertifika bozulursa): sunucudaki `.env` içinde `SITE_ADDRESS=:80` yap, `docker compose up -d web`.
- [ ] **CSP aktif.** A: Excalidraw'da bir şey yüklenmezse tarayıcı konsolunda "Content-Security-Policy" hatası var mı bak, `deploy/Caddyfile` içindeki CSP satırında izin verilen kaynağı birlikte genişletelim. Şu an izinli dış kaynaklar: `esm.sh` ve `unpkg.com` (Excalidraw fontları).
- [ ] **Backend container'ı salt okunur ve root değil.** Kod sadece `/data` (PDF'ler) ve `/tmp` altına yazabilir. B: başka bir yere dosya yazan kod olursa haber ver.
- [ ] **Backend container'ında `python -m eval.run` çalışmaz** (salt okunur). Eval'i lokalde çalıştırıp `eval/results/latest.json`'ı commit'leyin; `/api/eval` onu gösterir.
- [ ] **Jüri öncesi DB temizliği** (SCOPE §8): `ssh root@group7.gdgoncampusyu.com "cd /opt/metis && docker compose down && docker volume rm metis_pgdata metis_appdata && docker compose up -d"`. Bu komut **sertifikaya dokunmaz** (`caddy_data` kalır).
