# C'den ekibe notlar: contract farkları ve istekler

Branch: `c/ingest-learner-verifier`. Contract (`SCOPE-v2.md` §4) ile farklar ve her kişiden beklenenler.
Bir maddeyi konuştuktan sonra ✅ koyalım.

---

## B (Sude): agent core

### Contract farkları (C tarafı kararlaştırdı, B'nin onayı gerekiyor)
- [ ] **Learner ve verifier fonksiyonları `async`.** İmzalar §4.6.1 / §4.8 ile aynı, sadece `await` ile çağrılıyor.
  ```python
  from app import learner
  from app.verifier import verify_steps
  topic_id = await learner.upsert_topic(doc_id, "Eigenvalues", [12])
  res = await verify_steps(["2x + 3 = 7", "2x = 4", "x = 3"], "equation")
  ```
  Sebep: DB async SQLAlchemy, verifier ayrı süreçte çalışıyor. Sync olsaydı event loop'u bloklardı.
- [ ] **Verifier numaralandırması 1-based** (§4.8 bunu belirtmiyordu).
  - `transitions[k].i = i` → "satır i, bir önceki satırla karşılaştırıldı" (i = 2..n)
  - `first_error_idx` → ilk `not_equivalent` satırın 1-based numarası, yoksa `None`
  - Check-my-work'teki satır numaralarıyla (1..n) aynı, yani `annotate` doğrudan bu numaranın rect'ini hedefleyebilir.
- [ ] **Yeni fonksiyon (ekleme):** `await learner.set_hypothesis_status(hypothesis_id, "confirmed" | "rejected", evidence_id)`
  Diagnostic soru cevaplandıktan sonra hipotezi kapatmak için. I3 gereği evidence zorunlu.
- [ ] **Yardımcı fonksiyon (ekleme):** `await learner.topic_evidence(topic_id)` bir konunun son kanıtlarını döner. "Ne çalışmalıyım?" cevabında kanıt göstermek için.
- [ ] **Hatalar:** hatalı girdi `learner.LearnerError` (ValueError) fırlatır. Mesajını modele tool hatası olarak dönebilirsin. Kanıtsız yazma (I3) da bu hatayı verir.
- [ ] **`verify_steps` asla exception fırlatmaz.** Timeout (3 sn) veya çökme olursa ilgili adımlar `unparsed` döner. Atlanan (okunamayan) bir satırdan sonraki satır asla `not_equivalent` olmaz (I1 güvencesi).

### Kullanabileceğin hazır şeyler
- [ ] `app.ingest.service.canvas_words(page_row)` PDF koordinatlarını tuval koordinatına çeviren tek ortak fonksiyon. Anchor-text → rect için bunu kullan, PDF hesabını tekrar yazma.
- [ ] `app.ingest.service.get_pages(session, doc_id)`, `page_rect(page)` da hazır.
- [ ] `pages.tsv` (Postgres `simple` tsvector) `search_document` için hazır: `where tsv @@ plainto_tsquery('simple', :q)`.

### `main.py` (ortak dosya) değişiklikleri
- [ ] `lifespan` eklendi: açılışta `Base.metadata.create_all` (migration yok) ve verifier ısınması. **Kendi tablolarını `Base`'e kaydedip modülü `main.py`'de import etmen yeterli** (bkz. `_ingest_tables` satırı).
- [ ] `RateLimitMiddleware`: IP başına `/api/chat` 20/dk, `/api/events` 120/dk, `/api/quizzes/*` 60/dk, upload 10/10 dk. Demo sırasında takılırsa `app/ratelimit.py` içindeki `LIMITS`.
- [ ] FastAPI'nin 422 doğrulama hataları da `{"error": {...}}` şeklinde dönüyor.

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

- [ ] **Herkes ~7 el yazısı çözüm** yazmalı (toplam 15 hatalı + 5 doğru). Talimat: `backend/eval/data/handwritten/README.md`.
- [ ] **Trigger senaryolarının etiketlerini gözden geçirin:** `backend/eval/data/trigger_scenarios.json`. 20 senaryoyu ben taslak olarak etiketledim, plan ekibin etiketlemesini istiyor.
- [ ] **Verifier skoru (%100 / %0 yanlış kırmızı) yalnız başına sunulmasın:** o set verifier'ı yazarken hazırlandı. Slayttaki asıl sayı, el yazısı setinde "vision + Verifier" ile "sadece vision" karşılaştırması.

---

## Duygu (C), deploy için bekleyenler
- [ ] Sunucu bilgileri (IP, kullanıcı, şifre): Duygu dolduracak.
- [ ] `.env` sunucuda: `POSTGRES_PASSWORD` gerçek bir şifre, `SITE_ADDRESS=:80` (HTTPS'e DNS ve 80/443 portları doğrulandıktan sonra geçilecek).
