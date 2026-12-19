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

Metis tek bir prompt'tan metin döndürmez. **İki hızlı bir sistemdir:** her olayda ~130 ms içinde "şimdi müdahale etmeli miyim?" kararını veren kalibre bir karar modeli (**System 1**) ve gerektiğinde araç çağırarak öğreten bir ajan (**System 2**). İkisinin arasında, model ne isterse istesin ihlal edilemeyen bir **değişmez katmanı** durur; matematiksel doğruluğa ise LLM değil **sembolik doğrulayıcı** karar verir.

- **Kullanılan LLM Sağlayıcı / Model:** Anthropic Claude (Tutor ve el yazısı okuma; canlıda Claude Sonnet 5.5, OpenRouter üzerinden; `ANTHROPIC_API_KEY` verilirse doğrudan Anthropic API). Tur sonrası yansıtma Claude Haiku 5.5. Tetikleyici kapıda Jev (`typesafe/jev-1.16`, kalibre karar modeli). Model `MODEL` ayarıyla seçilir. Matematik doğrulaması LLM değil, SymPy.
- **Agent Araçları (Tools, 13):**
  - *Belge:* `get_page_text`, `search_document`
  - *Tuval:* `highlight`, `annotate` (daire/kutu/alt çizgi + not + ok; hedef: metin, öğrencinin çizimi, kontrol edilmiş satır ya da **PDF'teki şekil ve bölgesi**), `write_text` (el yazısı fontuyla), `pan_to`, `erase`
  - *Kontrol:* `check_handwritten_work` (satırları ayır → görsel okuma → SymPy doğrulayıcı), `recheck_work` (öğrenci "şunu yanlış okudun" derse)
  - *Öğrenme:* `make_quiz`, `record_hypotheses`, `resolve_hypotheses`, `study_overview`

- **Çok Adımlı Akış:**
  1. **Olay alınır:** öğrencinin sorusu ya da davranış olayı (sayfada takılma, el yazısı bloğunu bitirme, test cevabı), görünen sayfalar ve ekran görüntüsüyle.
  2. **Kapı karar verir (System 1):** kurallar + Jev → sessiz kal / tuvalde teklif / hemen yardım. Karar gerekçesiyle günlüğe yazılır.
  3. **Tutor araçlarla çalışır (System 2):** belge haritasına bakar, doğru sayfaya gider, metni ya da şekli işaretler, çözümü kontrol eder, test üretir. Komutlar SSE ile canlı akar.
  4. **Sonuç doğrulanır:** kırmızı işaret yalnızca SymPy "yanlış" derse; değişmez katmanı her araç çağrısını denetler.
  5. **Öğrenci modeli güncellenir:** test ve kontrol sonuçları kanıt olur (BKT, hata hipotezleri).
  6. **Metis kendini değerlendirir:** tur sonrası yansıtma, bu öğrencide neyin işe yaradığını kanıtıyla not eder; sonraki turlar buna göre şekillenir.

```mermaid
flowchart TB
  S["Öğrenci · tuval<br/>soru · el yazısı · bekleme · test cevabı"]
  subgraph SYS1["System 1 · ne zaman yardım? (~130 ms)"]
    G["Tetikleyici kapı<br/>kurallar → Jev → yedek kurallar → I4"]
  end
  subgraph SYS2["System 2 · nasıl yardım? (Tutor araç döngüsü)"]
    P["Algı<br/>ekran görüntüsü · görünen sayfalar · şekiller<br/>belge haritası · öğrenci modeli · öğretim notları<br/>PDF içeriği veri olarak (I6)"]
    T["Claude<br/>aracı seçer → sonucu görür → devam eder<br/>tur bütçesi: 12 araç, 45 sn (I5)"]
    X["Araçlar<br/>belge · kontrol · test · öğrenci modeli"]
    C["Tuval araçları<br/>vurgula · işaretle · yaz · git · sil"]
    I["Değişmez katmanı<br/>I1 · komut doğrulayıcı · 25 eleman"]
    P --> T
    T -->|araç çağrısı| X
    T -->|araç çağrısı| C
    C --> I
    I -->|ret + nedeni| T
    X -->|sonuç| T
  end
  S -->|olay + bağlam| G
  S -->|soru| T
  G -->|stay_silent| L[("Karar günlüğü<br/>Neden? paneli")]
  G -->|offer_help_softly| O["Tuvalde teklif"]
  G -->|step_in_now · teklif kabulü · test sonucu| T
  X --> V["SymPy doğrulayıcı"]
  I -->|"SSE: tuval komutları"| S
  T -->|"SSE: metin"| S
  T --> L
  T -. tur sonrası .-> R["Yansıtma (Hermes tarzı)<br/>kanıtlı öğretim notları"]
  R -->|Öğrendim| L
  R -. sonraki tur .-> P
```

### Harness: beş bileşen

| Bileşen | Ne yapar | Kod |
|---|---|---|
| **Algı (bağlam)** | *Odak + çevresel görüş.* Tam metin yalnızca ekrandaki sayfalardan gelir. Belgenin geri kalanı, her sayfa için tek satırlık bir **belge haritasıyla** (başlıklar, terimler, şekiller) konuşmanın başında bir kez verilir ve cache'te kalır; ajan gerekeni kendisi okur ya da arar (benzerlik skoruna dayalı RAG değil, ajanın kendi kararı). Ekran görüntüsü, PDF'teki **şekiller** (id, konum, altyazı), tuval durumu, öğrenci modeli ve öğretim notları da her turun bağlamındadır. PDF içeriği her zaman `<document>` etiketinde, veri olarak gider (I6). | `prompts.py`, `doc_map.py`, `figures.py` |
| **Karar (System 1)** | Her olayda ucuz kurallar, sonra Jev: üç sorunun (müdahale, yardım türü, öğrenci takıldı mı) olasılıkları ve güven değeri. 1,5 sn'de cevap yoksa ya da güven düşükse kurallar karar verir. Teklif sıklığı I4 ile sınırlı. | `trigger.py` |
| **Eylem (System 2)** | Messages API üzerinde kendi araç döngümüz: akışlı (streaming) yanıt, yalnızca eklenen geçmiş ve prompt caching. Model her turda hangi aracı hangi sırayla çağıracağını seçer; hatalı bir araç çağrısında hatayı okuyup düzeltir. | `tutor.py`, `turns.py` |
| **Değişmez katmanı** | Araçları saran decorator'lar. Model asla ham koordinat vermez: hedefi adlandırır (metin, eleman id'si, kontrol edilmiş satır, şekil), konumu kod hesaplar. Tuval araçlarını sarar: kırmızı işaret yalnızca doğrulayıcı onaylarsa (I1), koordinatlar belgenin içinde, tur başına en fazla 25 eleman. Araç sayısı ve süre bütçesi (I5) döngünün kendisinde. İhlal reddedilir ve nedeni modele bildirilir. | `invariants.py`, `geometry.py` |
| **Hafıza ve öğrenme** | Konuşma, karar günlüğü ve kontrol sonuçları Postgres'te. Öğrenci modeli kanıtla güncellenir (BKT, hata hipotezleri, I3). Her turdan sonra arka planda bir **yansıtma** çalışır ve bu öğrenci için neyin işe yaradığını kanıtıyla not eder; notlar öğrenciye aittir, yeni belgelere de taşınır. | `learning.py`, `reflection.py` |

Her tur karar günlüğüne çağrılan araçlar, token, maliyet ve kullanılan öğretim notlarıyla yazılır; arayüzde **Neden?** paneli bunu gösterir.

### Tasarım kararları

- **Sabit bir zincir değil.** Model her turda kendi planını kurar: aynı soru farklı bağlamlarda farklı araç yollarıyla çözülür. Sabit adımlar yalnızca güvenilirliğin esneklikten önemli olduğu yerlerde var: `check_handwritten_work`'ün içi (böl → kırp → oku → doğrula) ve tetikleyici kapı.
- **Öner / doğrula.** LLM okur ve önerir, karar deterministik kodundur: el yazısı satırını model okur, hatanın yerini SymPy bulur; test cevap anahtarları da doğrulayıcıdan geçer.
- **Framework yok.** Değişmez katmanının model ile tuval arasında, bizim kodumuzda durması gerektiği için döngü kendi yazdığımız ince bir katman.
- **Zarif bozulma.** Jev yavaşsa kurallar, harita ya da şekiller okunamazsa tur yine çalışır; LLM anahtarı yoksa açık bir hata gösterilir, sahte cevap verilmez.

### Ajanlar ve model bileşenleri

Öğrenciyle **tek bir ajan** konuşur. Diğer model bileşenleri ajan değildir: her biri tek bir işi yapan, tek çağrılık yardımcılardır. Böylece öğrenci çelişen iki ses duymaz ve her kararın sahibi bellidir.

| Bileşen | Tür | Model | Görevi |
|---|---|---|---|
| **Tutor** | Ajan (araç döngüsü) | Claude Sonnet 5.5 | Öğretir: hangi aracı hangi sırayla çağıracağına her turda kendisi karar verir |
| **Tetikleyici kapı** | Yönlendirici (router) | Jev + kurallar | Her olayda "ne zaman, ne tür yardım?" kararını ~130 ms'de verir |
| **Görsel okuyucu** | Tek çağrı, araç içinde | Claude | El yazısı satırlarını metne çevirir (`check_handwritten_work` içinde) |
| **Doğrulayıcı** | Deterministik | SymPy (LLM değil) | Adımlar arası eşdeğerliği kontrol eder; kırmızı işaretin tek dayanağı |
| **Test notlayıcı** | Tek çağrı | Claude | Kısa cevaplı soruları anahtara göre notlar (çoktan seçmeli ve hesaplamalı sorular kodla) |
| **Yansıtıcı** | Arka plan, tur sonrası | Claude Haiku 5.5 | Bu öğrencide neyin işe yaradığını kanıtıyla öğretim notuna çevirir |

### Kullanılan tasarım desenleri

**Ajan düzeyinde:**

| Desen | Metis'te nerede |
|---|---|
| **Çift süreç (System 1 / System 2)** | Hızlı, ucuz karar modeli (Jev) ve yavaş, derin düşünen ajan (Tutor) |
| **Yönlendirici iş akışı + otonom ajan** | Kapı sabit bir iş akışı (öngörülebilir olmalı), Tutor serbest bir ajan (esnek olmalı) |
| **Ajan döngüsü (ReAct)** | Tutor: düşün → araç çağır → sonucu gör → devam et |
| **Öner / doğrula** | Model okur ve önerir, doğrulayıcı karar verir; test anahtarları da doğrulanır |
| **Değerlendirici geri bildirimi** | Kural ihlali reddedilir, nedeni modele döner, model kendini düzeltir |
| **Yansıtma (reflection) ve kalıcı hafıza** | Tur sonrası öz değerlendirme, öğrenciye ait kanıtlı notlar |
| **Odak + çevresel görüş (bağlam mühendisliği)** | Görünen sayfalar tam, belgenin geri kalanı haritada; ajan gerekeni kendisi çeker |

**Kod düzeyinde:**

| Desen | Metis'te nerede |
|---|---|
| **Decorator** | `GuardedTool`: I1, I5 ve komut doğrulayıcı araçları sarar; araçlar kural bilmez |
| **Command** | Araçlar tuvali değiştirmez, `UICommand` üretir; frontend uygular |
| **Publish / subscribe** | `StreamHub`: tur olayları SSE ile o belgeyi açık tutan her sekmeye gider |
| **Ports & adapters (Strategy)** | LLM (Anthropic / OpenRouter / test), belge kaynağı (DB / stub), karar verici (Jev / kurallar) |
| **Null Object** | `MockTutor`, `UnavailableTutor`: gerçek Tutor'la aynı arayüz, LLM yok |
| **Anahtar başına kilit** | Belge başına tek tur; sohbetler sıraya girer, proaktif olaylar meşgulken düşer |
| **Append-only log** | Konuşma geçmişi ve karar günlüğü yalnızca eklenerek büyür (prompt cache bozulmaz) |
| **Tek doğruluk kaynağı** | Tuvalde ne olduğunu `elements_summary` söyler, konuşma geçmişi değil |

### Bütün belgeye dikkat

Model ekrandaki sayfalara odaklanır ama **bütün belgenin haritası** elindedir: her sayfa için başlıklar, öne çıkan terimler ve şekiller, tek satırda. Harita LLM kullanmadan, sayfa metninden çıkarılır; konuşmanın başında bir kez verilir ve cache'te kalır, yani her soruda neredeyse bedavadır. Böylece 1. sayfadayken sorulan bir soruda Metis cevabın 8. sayfada olduğunu bilir, oraya gider ve ilgili cümleyi vurgular. Bütün PDF'i bağlama doldurmadığımız için 50 sayfalık belgede de hızlı ve ucuzdur.

- 10 sayfalık belge, başka sayfalar hakkında 5 soru: doğru sayfa **5/5**; aynı sonuca araç çağrısı **26 → 13**.
- "Bu notlar neyi kapsıyor?" sorusu sayfaları tek tek okuyarak 10 çağrı yerine haritadan **0–1 çağrıyla** cevaplanır.

### Öğrenciye göre öğretim (pedagojik hafıza)

Hermes Agent'ın kendini geliştirme fikrinden esinlendik. Öğrenci "çok uzun, kayboldum" deyip kısa bir anlatımdan sonra "şimdi anladım" dediğinde Metis bunu bir derse çevirir ("bu öğrenciye kısa, maddeli anlat"), kanıtını (öğrencinin mesajı) ekler ve panelde **Öğrendim** olarak gösterir. Notlar en fazla 5 tanedir; yeni kanıt geldikçe güncellenir ya da silinir, talimat gibi duran notlar reddedilir. Model eğitilmez: notlar her turun bağlamına girer (context steering).

- Ölçüm (taze geçmiş, 3 konu × 2): somut örnekle başlama oranı notsuz **0/6**, notlu **5/6**.
- Canlı sunucuda, belgeler arası: kısa anlatımı öğrenen öğrenciye yeni bir belgede aynı soru **44 kelime**, öğrenmemiş öğrenciye **85 kelime**.

**Ölçülen sonuçlar** (`cd backend && uv run python -m eval.run --update-readme` bu tabloyu yeniler):

<!-- EVAL:START -->
| Suite | Set | Result |
|---|---|---|
| Verifier (typed lines) | 27 solutions, 16 with a planted error | first-error localisation **100 %** · false red marks **0 %** · unverified lines 2 % · p50 9 ms |
| Check my work + ablation | – | skipped: hooks transcribe_lines / vision_only_first_error missing (B) |
| Trigger gate | – | skipped: hook trigger_decision missing (B) |
| Hint quality | – | skipped: hook generate_hint missing (B) |
<!-- EVAL:END -->

Tablo dışı ölçümler (bağlantılar eklendikten sonra, Claude Haiku 5.5 ile):

- **Tetikleyici kapı** (20 senaryo): Jev + kurallar etiketlerle **%95** uyumlu; karar süresi p50 **131 ms** (aynı kararı Tutor'a sormak 1553 ms).
- **El yazısı kontrolü** (27 sentetik çözüm görseli): ilk hatanın yeri **%100** doğru, yanlış kırmızı işaret **%0**.


## Arayüz

- **Sonsuz tuval** (Excalidraw): PDF sayfaları kilitli görüntüler; kalem, fare, kalemle tablet ya da klavyeyle yazı.
- **Sorma kutusu** her yerde açılır (`Shift+Boşluk` ya da "Sor"): seçili işaretler soruya bağlanır. Metis başka sayfaya giderse kutu da gelir; "↩ Soruya dön" ile geri dönülür.
- **Test kartları** tuvalde kalır; yanlış cevabın yanına Metis el yazısıyla ipucu yazar.
- **Geçmiş**, **Neden?** (her kararın gerekçesi), **Konular** (hakimiyet, kanıtlar, olası hata nedenleri) yan panelleri.
- Arayüz Türkçe (`frontend/src/locales/tr.json`).
- **Landing sayfası**: giriş yapmamış ziyaretçi önce Metis'in ne yaptığını görür; "Ücretsiz başla" kayıt ekranına (`#kayit`), "Hesap açmadan dene" deneme moduna (`?mock`) götürür.

### Kullanılabilirlik: HCI ilkeleri

Arayüz insan-bilgisayar etkileşimi (HCI) ilkeleri gözetilerek tasarlandı. Ortak etkileşim katmanı (`frontend/src/theme.css`) bu kuralları her kontrole aynı şekilde uygular.

**Nielsen'in 10 kullanılabilirlik ilkesi**

| İlke | Metis'te |
|---|---|
| Sistem durumunun görünürlüğü | Metis çalışırken ne yaptığını söyler ("Düşünüyor…", "Quiz hazırlanıyor"); çizimler kalemle çiziliyormuş gibi canlanır; test kartı "2/3 cevaplandı", PDF indirme "Hazırlanıyor… 3/12" gösterir. |
| Sistem ile gerçek dünya arasında uyum | Kitap, kalem, fosforlu kalem ve kenar notu metaforu; Metis el yazısıyla yazar; dil Türkçe ve öğrencinin dili. |
| Kullanıcı kontrolü ve özgürlüğü | Metis'in önerileri "Şimdi değil" ile geri çevrilir; kapatılan soru kutusu Geçmiş'te kalır; Metis başka sayfaya giderse "↩ Soruya dön"; `Esc` soru kutusunu ve menüleri kapatır; tuvalde geri al. |
| Tutarlılık ve standartlar | Tek tasarım token seti; bütün açılır pencereler aynı yüzey ve girişle gelir; her düğmede aynı üzerine gelme, basma, odak ve devre dışı durumları. |
| Hata önleme | Silmeden önce onay; şifre kuralları gönderilmeden kontrol edilir; bir satıra kırmızı işaret yalnızca sembolik doğrulayıcı "eşdeğer değil" derse konur (yanlış alarm yok). |
| Hatırlamak yerine tanıma | Metis sayfayı görür, öğrenci bağlamı yeniden anlatmaz; cevaplar soru sorulan yerde durur; sayfa referansları tıklanınca o sayfaya götürür. |
| Esneklik ve kullanım verimliliği | `Shift+Boşluk` imlecin yerinde soru açar, `⌘/Ctrl+Shift+Boşluk` sesli sorar; işaretlenen yer soruya kendiliğinden eklenir; kalem, fare veya klavye. |
| Estetik ve minimalist tasarım | Sağ üstte tek birincil eylem ("Sor"), tek panel grubu ve bir "daha fazla" menüsü; yardım teklifi ekranı kaplamaz, sayfanın üstünde küçük bir kart olarak çıkar ve görmezden gelinebilir. |
| Hataları tanıma, teşhis ve düzeltme | Hata mesajları nedenini söyler ("Sunucuya ulaşılamıyor", şifrenin neden reddedildiği); Metis el yazısında ne okuduğunu yazar, öğrenci yanlış okunanı düzeltir; yanlış test cevabında cevap değil ipucu ve sayfa verilir. |
| Yardım ve dokümantasyon | "Neden?" paneli Metis'in her kararının gerekçesini gösterir; düğmelerin üzerine gelince kısayollar ve ne yaptıkları yazar. |

**Gestalt ilkeleri**

- **Yakınlık:** Soru kutusu sorulan yerde açılır; test kartı soru kutusunun, ipuçları test kartının yanına yerleşir; Metis'in notları ilgili satırın kenarına düşer. Birbirine ait olan yan yana durur (PDF dışa aktarma da bu grupları aynı sayfada tutar).
- **Benzerlik:** Renk anlamı her yerde aynıdır: kırmızı doğrulanmış hata, turuncu doğrulanamayan adım, mavi not; testte doğru yeşil, yanlış kırmızı. Metis'in yazısı el yazısı fontuyla öğrencinin mürekkebinden ayrılır.
- **Ortak bölge:** Her soru-cevap konuşması ve her test kendi kartının içindedir.
- **Süreklilik:** Metis'in okları kenar notunu anlattığı satıra bağlar.
- **Şekil-zemin:** Kitap sayfası kilitli zemindir; vurgular yarı saydam, açılır pencereler gölgeyle zeminden ayrılır.

**Diğer yasalar ve erişilebilirlik**

- **Fitts yasası:** Tıklanabilir hedefler en az 32 px.
- **Hick yasası:** Her yüzeyde tek birincil eylem; seçenekler gruplanır, az kullanılanlar "daha fazla" menüsünde.
- **Doherty eşiği:** Her etkileşime 100 ms içinde görsel geri bildirim, geçişler en fazla 200 ms.
- **Erişilebilirlik:** Klavye kullanıcıları için görünür odak halkası; sistemde "hareketi azalt" seçiliyse animasyonlar durur; süs niteliğindeki görseller ekran okuyuculardan gizlenir.

## Teknoloji Yığını ve Sunucu Yayını

- **Frontend:** React 19 + Vite + TypeScript, Excalidraw 0.18, zustand, i18next, KaTeX
- **Backend:** Python 3.12, FastAPI, Anthropic SDK, PyMuPDF, SymPy, SQLAlchemy (async)
- **Veritabanı:** PostgreSQL
- **Deploy Yöntemi:** Docker Compose + Caddy (reverse proxy, Let's Encrypt HTTPS), tek Linux sunucu
- **Kullanılan Hazır Template / Starter / MCP (varsa):** Vite `react-ts` template, `uv init`, Excalidraw (MIT), `@excalidraw/mermaid-to-excalidraw`, DejaVu Sans (matematik sembolleri için alt küme, lisansı `frontend/src/fonts/`). Geliştirmede Claude Code kullanıldı.
- **Backend ↔ frontend sözleşmesi:** `backend/app/contracts/models.py` (pydantic) tek kaynak; TypeScript tipleri ondan üretilir (`npm run gen:contracts`).

## Kurulum ve Çalıştırma (Lokal)

1. `.env.example` dosyasını `.env` olarak kopyalayıp gerekli anahtarları girin (`ANTHROPIC_API_KEY` ya da `OPENROUTER_API_KEY`). Jev ayrı bir anahtar istemez, `OPENROUTER_API_KEY` ile çalışır; `JEV_ENABLED=0` yalnızca kuralları kullanır.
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

- **Şekiller:** Metis PDF'teki resim ve grafikleri bulup gösterebilir, ama işaret kaba: şeklin tamamı ya da dokuzda biri (3×3 ızgara); asıl noktayı yanına yazdığı notla söyler. Devre şeması gibi yeni şemaları kendisi çizemez; taranmış sayfalarda şekiller bulunamayabilir.
- **Test kartları** tarayıcıda (localStorage) saklanır: başka bir cihazdan açınca görünmez. Öğrenci modeli ve sohbet geçmişi ise sunucuda.
- **Eval:** Yukarıdaki tablo, model bağlantıları (hooks) eklenmeden önceki bir çalıştırmadan; bu yüzden check-my-work, tetikleyici ve ipucu satırları "atlandı" görünüyor. Bağlantılar artık var; bu setlerin ayrı ölçümleri tablonun altında. İpucu kalitesi seti hakem olarak doğrudan Anthropic API anahtarı ister.
- **Tuvaldeki matematik** düz metin olarak yazılır (√, ², ≠ gibi semboller destekli); kesir ve matris gibi LaTeX yapıları yalnızca sorma kutusunda görüntülenir.
- **Matematik kontrolü** cebirsel adımlar içindir; türev/integral gösterimi okunur ama "doğrulanamadı" (turuncu) olarak işaretlenir, asla kırmızı değil.
- En iyi deneyim masaüstü ya da kalemli tablette; arayüz şimdilik yalnızca Türkçe.
- PDF en fazla 20 MB ve 50 sayfa.
- Sesli soru tarayıcının konuşma tanımasını kullanır (Chrome/Edge'de Türkçe en iyi sonuç).
- Model çıktısı deterministik değildir; invariant'lar davranışı sınırlar ama her turda aynı çizimi garanti etmez.

## Gelecek Çalışmalar

Metis bir hackathon MVP'si: yukarıdaki kısıtların çoğu bilinçli kapsam kararları ve sıradaki adımlar belli:

- **Daha büyük ve gerçek veriyle eval:** gerçek öğrenci el yazısı, daha fazla tetikleyici senaryosu ve öğrenci başına öğretimin uzun dönemli etkisi.
- **Şekillerle daha ince etkileşim:** şeklin içinde nokta atışı işaretleme, taranmış sayfalar için OCR ve Metis'in kendi şemalarını çizmesi.
- **Daha kapsamlı matematik kontrolü:** türev, integral ve limit adımlarının da sembolik doğrulanması.
- **Aralıklı tekrar:** öğrenci modeline dayanarak doğru zamanda tekrar soruları.
- **Hız:** ilk cevabın daha erken akması ve sık kullanılan araç adımlarının birleştirilmesi.
- **Her yerde aynı deneyim:** test kartlarının sunucuda tutulması, mobil arayüz ve başka diller.
