# GDG Agentic Hackathon – Katılımcı Rehberi

GDG On Campus Yaşar Üniversitesi tarafından düzenlenen GDG Agentic Hackathon'a hoş geldiniz. Bu doküman gün boyunca geçerli tema, teknik beklentiler, kurallar, teslim adımları ve değerlendirme kriterlerini özetler.

## 1. Tema ve hedef

- Katılım: 13 takım, her takımda 3 kişi.
- Tema: **Eğitim**. Problemi ve çözümü takımlar belirler.
- Duyuru ve teknik destek kanalı: **GDG on Campus Hackathon Duyuru** WhatsApp grubu.

Eğitim yalnızca ders anlatan veya PDF özetleyen bir sohbet botundan ibaret değildir. Probleminizi seçerken aşağıdaki açılardan herhangi birine (veya kendi belirleyeceğiniz başka bir eğitim problemine) odaklanabilirsiniz:

- **Öğrenme ve pratik:** Kişiselleştirilmiş öğrenme takibi, eksik tespiti, uygulamalı geri bildirim.
- **Eğitmen ve değerlendirme:** Ders hazırlığı, ölçme-değerlendirme, ödev/proje inceleme yükünü azaltma.
- **Akademik ve kariyer gelişimi:** Araştırma süreçleri, proje/staj/mülakat hazırlığı, kaynak yönetimi.
- **Erişilebilirlik:** Farklı öğrenme hızlarına, dil veya erişim engellerine yönelik çözümler.

Değerlendirmede öne çıkmak için iki temel noktaya dikkat edin:

- **Neden agent?** Yalnızca tek bir prompt alıp metin döndüren sohbet arayüzleri yerine; tool-calling, çok adımlı karar/aksiyon veya bellek/RAG kullanarak normal bir web uygulamasının ya da tek bir prompt'un yapamadığı somut bir işi otonom yürüten sistemler geliştirin.
- **8 saat scope ilkesi:** Yarım kalmış büyük bir platform yerine dar ve somut bir eğitim problemini uçtan uca temiz çözen, canlıda çalışan bir ürün hedefleyin.

## 2. Saat planı

| Saat | Aşama | Detay |
|---|---|---|
| 11:00 | Açılış | Açılış konuşması, tema ve bu dokümanın paylaşımı |
| 11:00 – 19:00 | Geliştirme (8 saat) | Proje geliştirme, agent entegrasyonu ve canlı sunucuya deploy |
| 18:30 | Son deploy hatırlatması | Yeni özellik eklemeyi durdurup canlı yayını ve README dosyasını kontrol etme |
| 19:00 | Code freeze ve teslim | Google Teslim Formu kapanır; 19:00 sonrası yeni özellik commit'leri değerlendirilmez |
| 19:00 – 19:45 | Jüri ön inceleme ve hazırlık | Jüriler teslim edilen projeleri ön incelemeye alır; takımlar dinlenir ve sunum kurası çekilir |
| 19:45 | Sunumlar ve demolar | Her takıma 5 dk sunum + canlı demo, ardından 3 dk jüri soru-cevap |
| Sunumlar sonrası | Değerlendirme ve ödül | Puanların kesinleştirilmesi ve ödül töreni |

## 3. Altyapı ve AI erişimi

- Her takıma kendi uygulamasını yayınlaması için 1 adet sunucu (VM) ve `groupX.gdgoncampusyu.com` (`group1` – `group13`) subdomain'i sağlanır. Alt servisler için wildcard yönlendirme aktiftir (`api.groupX.gdgoncampusyu.com`, `web.groupX.gdgoncampusyu.com` gibi). Sunucu erişim bilgileri (IP, kullanıcı adı, şifre) takımlara özelden iletilir.
- Uygulamanızı veritabanı dahil canlı sunucuda çalışır hâle getirmeniz gerekir; canlı link teslim anından (`19:00`) sunumların sonuna kadar erişilebilir kalmalıdır.
- Yayın için **HTTP yeterlidir**; HTTPS/SSL zorunlu değildir.
- Sponsor Learnrithm tarafından katılımcılara 8 saatlik **Claude Code** erişimi ve projelerde kullanılmak üzere **LLM API anahtarı** sağlanır. Erişim detayları etkinlik başında ve e-posta ile paylaşılır; limit sorunu yaşarsanız organizasyon ekibine bildirin, hızlıca destek sağlanacaktır.
- Kişisel LLM API anahtarlarınızı kullanmak isterseniz serbesttir; sponsor erişimi tüm takımlara eşit başlangıç imkânı sağlamak için sunulmaktadır.
- Güvenlik kuralı: Hiçbir API anahtarı, token veya sunucu şifresi GitHub deposuna gönderilmemelidir. Gizli bilgileri `.env` dosyasında tutun ve `.gitignore` içine ekleyin.

## 4. Kurallar

1. **Sıfırdan başlama:** Projedeki ilk geliştirme commit'i `11:00` sonrası olmalıdır; önceden hazırlanmış projeler değerlendirme dışı bırakılır.
2. **Açık kaynak ve beyan:** Açık kaynak kütüphaneler, web framework'leri, starter/boilerplate'ler, Claude Code ve MCP araçları serbesttir. Kullanılan hazır şablon veya bileşenler `README.md` dosyasında kısaca belirtilmelidir.
3. **Kod hakimiyeti:** AI araçlarıyla kod üretmek serbesttir; ancak takım kendi kodunu ve agent mimarisini soru-cevap bölümünde açıklayabilmelidir.
4. **Public repo ve demo hesabı:** GitHub reposu `19:00` itibarıyla **public** olmalıdır. Uygulamada giriş ekranı varsa jürilerin test edebilmesi için `README.md` ve teslim formunda hazır bir test hesabı paylaşın.
5. **Gerçek çalışma ve code freeze:** Sabitlenmiş (hardcoded) veya sahte AI yanıtları puan kaybettirir. `19:00` sonrasında yeni özellik ekleyen commit'ler değerlendirilmez (yalnızca zorunlu sunucu restart'ı organizasyon bilgisi dahilinde yapılabilir).

## 5. Teslim ve sunum

- `19:00` itibarıyla **GDG on Campus Hackathon Duyuru** grubunda paylaşılacak **Google Teslim Formu** üzerinden şu bilgiler iletilir: Takım numarası (`Group 1` – `Group 13`), proje adı, canlı uygulama URL'si (`http://groupX.gdgoncampusyu.com`), public GitHub repo URL'si, varsa demo/test hesabı ve opsiyonel sunum bağlantısı.
- GitHub deponuzun kök dizininde paylaşacağımız standart `README.md` şablonunu doldurun ve basit bir mimari akış (örneğin `UI -> Agent -> Tools/DB`) ekleyin.
- Sunumlar geçişlerde vakit kaybetmemek için ortak sunum bilgisayarı üzerinden yapılır. Her takımın 5 dakika sunum/canlı demo ve 3 dakika soru-cevap süresi vardır; uzun slaytlar yerine çalışan ürüne ve agent akışına odaklanın.

## 6. Değerlendirme

Jüriler `19:00 – 19:45` arasında projelerinizi önceden inceleyecek, sunum sırasında ise tüm puanları kesinleştirecektir. Değerlendirme 100 ana puan ve en fazla 10 bonus puan üzerinden yapılır.

| Kriter | Değerlendirilen | En yüksek puan |
|---|---|---:|
| Fonksiyonellik ve çalışan ürün | Uygulamanın canlıda uçtan uca ve kararlı çalışması | 25 |
| Altyapı, deploy ve güvenlik | Sunucu kurulumu, canlı yayın kararlılığı ve temel güvenlik | 15 |
| Kod kalitesi ve agentic mimari | Temiz kod/mimari ve gerçek bir agent akışı | 15 |
| Kullanıcı deneyimi ve arayüz | Anlaşılır arayüz ve akıcı kullanım | 15 |
| İnovasyon ve eğitim etkisi | Gerçek bir eğitim problemine özgün çözüm | 15 |
| Sunum, demo ve soru-cevap | Net anlatım, canlı demo ve sorulara hakimiyet | 15 |
| **Ana toplam** | | **100** |

Ana 100 puana ek olarak jüriler; güvenlik, deploy kalitesi, ileri teknik çözümler veya responsive tasarım gibi öne çıkan artılar için toplam en fazla 10 bonus puan verebilir.
