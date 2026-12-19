# C'den ekibe notlar: contract farkları ve istekler

Ekibe iletilecek her şey **sadece bu dosyada**. Contract (`SCOPE-v2.md` §4) ile farklar ve her kişiden beklenenler burada; başka bir yeri okumaya gerek yok.
Bir maddeyi konuştuktan sonra ✅ koyalım.

## Durum özeti (C)
| Alan | Durum |
|---|---|
| PDF yükleme, sayfa PNG'leri, kelime kutuları, scene API | ✅ canlıda |
| Learner model (BKT, kanıt, hipotez) | ✅ |
| Verifier (SymPy sandbox) | ✅ canlıda |
| Eval runner + `GET /api/eval` | ✅ verifier suite'i çalışıyor; diğerleri B'nin hook'larını bekliyor |
| El yazısı seti | ✅ 27 sentetik görsel; gerçek örnekler bekleniyor |
| Deploy + güvenlik | ✅ https://group7.gdgoncampusyu.com |
| `ANTHROPIC_API_KEY` | ⏳ anahtar sorunu var, sunucuda henüz boş |
| README, demo PDF, yedek video | ⏳ |

- [ ] **Branch `c/ingest-learner-verifier` main'e alınacak** (Duygu PR açar). A ve B upload/verifier/learner'ı ancak bundan sonra kullanabilir.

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
- [x] **`problem` parametresi eklendi** (branch `c/verifier-problem-docsource`): `verify_steps(lines, kind, problem=None)`. Problem verilirse `i = 1` = problem → 1. satır. Problemdeki talimat sözcükleri ("Çöz:", "Solve", "Find x if") parser'a gitmez, yani 1. satır asla bu yüzden kırmızı olmaz. `unparsed` adımlarda `method = None`.
- [x] **Okunamayan satırdan sonraki adım:** en son okunabilen satırla karşılaştırılır; `equivalent` dönebilir ama asla `not_equivalent` dönmez (`unparsed`'a çevrilir). Bu davranış kalıyor; **SCOPE metnini Sude düzeltecek.**
- [ ] **`verify_steps` asla exception fırlatmaz.** Timeout (3 sn) veya çökme olursa ilgili adımlar `unparsed` döner. Atlanan (okunamayan) bir satırdan sonraki satır asla `not_equivalent` olmaz (I1 güvencesi).

### Kullanabileceğin hazır şeyler
- [x] **`PgDocumentSource`** (`app/ingest/doc_source.py`): `DocumentSource` protokolünü `pages` tablosu üzerinden uygular, belge başına önbellekli. **`runtime.py`'de geçişi C yaptı** (Duygu'nun onayıyla, tek satır): agent artık yüklenen PDF'i okuyor. `StubDocumentSource` testler için duruyor.
- [ ] **`test_chat_api` testleri DB istiyor:** uygulama açılışında (`lifespan`) tablolar oluşturulduğu için DB yoksa bu 3 test düşüyor. Yerel Postgres ile 53/53 geçiyor. İstersen testlerde lifespan'i atlayan bir fixture ekleyebiliriz.
- [ ] `app.ingest.service.canvas_words(page_row)` PDF koordinatlarını tuval koordinatına çeviren tek ortak fonksiyon. Anchor-text → rect için bunu kullan, PDF hesabını tekrar yazma.
- [ ] `app.ingest.service.get_pages(session, doc_id)`, `page_rect(page)` da hazır.
- [ ] `pages.tsv` (Postgres `simple` tsvector) `search_document` için hazır: `where tsv @@ plainto_tsquery('simple', :q)`.

### `main.py` (ortak dosya) değişiklikleri
- [ ] `lifespan` eklendi: açılışta `Base.metadata.create_all` (migration yok) ve verifier ısınması. **Kendi tablolarını `Base`'e kaydedip modülü `main.py`'de import etmen yeterli** (bkz. `_ingest_tables` satırı).
- [ ] `RateLimitMiddleware`: IP başına `/api/chat` 20/dk, `/api/events` 120/dk, `/api/quizzes/*` 60/dk, upload 10/10 dk. Demo sırasında takılırsa `app/ratelimit.py` içindeki `LIMITS`.
- [x] FastAPI'nin 422 doğrulama hataları da `{"error": {...}}` şeklinde dönüyor. (Sude onayladı)

### Eval hook'ları (B'den istek)
`backend/app/agent/eval_hooks.py` dosyasında şu async fonksiyonlar (hepsi opsiyonel, imzalar `backend/eval/hooks.py` içinde):
- [ ] `transcribe_lines(image_png, n_lines) -> list[str]`: check-my-work'ün vision transkripsiyonu
- [ ] `vision_only_first_error(image_png, n_lines) -> int | None`: ablation, verifier olmadan sadece vision
- [ ] `trigger_decision(state) -> {intervention, help_kind, latency_ms, source}`
- [ ] `tutor_decision(state) -> {intervention, help_kind, latency_ms, source}`: sadece Tutor'la aynı karar, gecikme karşılaştırması için
- [ ] `generate_hint(sample, verify_result) -> str`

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
- [ ] **Upload hataları:** 400 (PDF değil), 413 (20 MB veya 40 sayfa üstü), 422 (okunamayan / şifreli PDF), 429 (rate limit). Hepsi `{"error": {"code", "message"}}` şeklinde.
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
