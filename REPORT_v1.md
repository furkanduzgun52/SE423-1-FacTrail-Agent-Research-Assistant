# Multi-Agent Research Assistant

**Ad Soyad:** <ADIM>  
**Ders:** <DERS ADI>  
**Demo:** <LİNK>

---

## 1. Problem
Büyük Dil Modelleri (LLM) doğrudan sorulan araştırma sorularına akıcı ve ikna edici yanıtlar verebilmektedir; ancak araçsız (tek-prompt) yaklaşımlarda iki temel güvenilirlik sorunu ortaya çıkmaktadır:
1. **Güncel Bilgi Eksikliği:** Modelin eğitim kesim tarihinden sonraki gelişmeler (örneğin yeni yasal düzenlemeler veya güncel bilimsel çalışmalar) yanıtlarda yer almaz veya yanlış hatırlanır.
2. **Kaynak ve Atıf Halüsinasyonu:** Model, var olmayan URL'ler uydurabilir veya gerçek bir URL verse bile ilgili iddiayı desteklemeyen/kırık (HTTP 404/403) bağlantılar üretebilir.

Bu projenin amacı, web araması ve sayfa okuma araçlarıyla donatılmış çok-ajanlı (multi-agent) bir araştırma boru hattı kurarak **her cümlesi doğrulanabilir bir kaynağa dayanan** ve uydurma atıf içermeyen kısa araştırma raporları üretmek ve bu sistemi araçsız tek-prompt baseline ile nicel olarak karşılaştırmaktır.

---

## 2. Mimari
Sistem, ortak bir bellek (`Workspace` sınıfı) üzerinde çalışan 4 uzman ajandan oluşan sıralı bir boru hattı kullanır:

```
Soru ──► [1. Planner] ──► Alt Sorular
                              │
                              ▼
                     [2. Searcher] ──(web_search, fetch_page, save_note)──┐
                                                                          ▼
                     [3. Fact-checker] ◄──(list_notes, set_note_status)──[Workspace]
                              │                                           ▲
                              ▼                                           │
                     [4. Writer] ──────(list_notes(usable_only=True))─────┘
                              │
                              ▼
                 Rapor + Otomatik ## Sources + Doğrulama
```

* **Özel Ajan Döngüsü (`run_agent`):** Her ajan `automatic_function_calling` devre dışı bırakılmış manuel bir araç-çağrı döngüsü (`max_turns` sınırlı) içinde çalışır. Model bir fonksiyon çağrısı döndürdüğünde araç yerel olarak çalıştırılır ve çıktı `types.Part.from_function_response` ile modele geri beslenir.
* **Planner:** Ana araştırma sorusunu 3-4 adet aranabilir alt soruya böler ve JSON formatında döndürür.
* **Searcher:** Her alt soru için `web_search` (DuckDuckGo / `ddgs`) ve `fetch_page` (BeautifulSoup ile HTML metin çıkarımı) araçlarını kullanarak birincil/resmi kaynaklardan `save_note` ile kanıt notları kaydeder.
* **Fact-checker:** `Workspace` üzerindeki tüm notları `list_notes` ile inceler; gerekirse ikinci bir bağımsız kaynak arayıp her nota `set_note_status` ile durum atar (`corroborated`, `single_source`, `contradicted`, `unreliable_source`).
* **Writer:** Yalnızca `usable_only=true` filtresinden geçen notları okur ve **her olgusal cümleyi `[n]` not kimliğiyle atıflayarak** 250-450 kelimelik Markdown raporu yazar.
* **Atıf Güvencesi (Citation Guarantee):** `Workspace.save_note` metodu, ilgili URL o çalışma sırasında `fetch_page` ile indirilmemişse veya alıntılanan metin (`quote`, en az 4 kelime) noktalama/boşluk normalizasyonu sonrasında sayfada **kelimesi kelimesine** geçmiyorsa notu reddeder (`REJECTED`). `## Sources` bölümü kod tarafından otomatik olarak `Workspace.notes` listesinden oluşturulur ve `validate_report` fonksiyonu raporun atıf geçerliliğini (`citation_validity`) ve atıfsız cümle sayısını denetler.

---

## 3. Yöntem ve Geliştirme Süreci
Projenin başlangıç kodu Anthropic Claude SDK (`anthropic`) üzerine yazılmış ancak çalıştırılmamıştı. Proje **Google Gemini API (`google-genai` SDK)** üzerine taşınarak çalışır hale getirildi ve değerlendirme boru hattı kuruldu:

1. **SDK ve API Dönüşümü (`agents.py`, `evaluate.py`, `requirements.txt`):**
   * `anthropic` bağımlılığı `google-genai>=1.0.0` (kurulan sürüm: `3.6.1`) ve `python-dotenv` ile değiştirildi.
   * `tools.py`'deki araç şemaları korunarak `_schema_to_fd` yardımcısıyla `types.FunctionDeclaration` ve `types.Tool` nesnelerine dönüştürüldü.
   * `generate_content` (classic API) üzerinde manuel tool-use döngüsü kuruldu; araç yanıtlarının `role="tool"` yerine `role="user"` ile gönderilmesi gerektiği hatası (`400 INVALID_ARGUMENT`) tespit edilip düzeltildi.
2. **Model Seçimi ve Hata/Kota Yönetimi:**
   * Kullanımdan kaldırılan `gemini-2.0-flash` / `gemini-2.5-flash` yerine erişilebilir ve aktif kota havuzuna sahip Flash Lite modelleri (`gemini-3.5-flash-lite` ve kota sınırına ulaşıldığında `gemini-3.1-flash-lite`) kullanıldı.
   * `429 RESOURCE_EXHAUSTED`, `503 UNAVAILABLE` ve `504 DEADLINE_EXCEEDED` hataları için `run_agent`, `baseline` ve `judge` fonksiyonlarına kademeli bekleme (`time.sleep`) ve yeniden deneme (retry) mantığı eklendi; `evaluate.py` soru aralarına bekleme ve kaldığı yerden devam etme (resume) özelliği eklendi.
3. **Atıf Kalitesinin İyileştirilmesi:**
   * İlk testlerde `writer` ajanının giriş/sonuç cümlelerini atıfsız bırakabildiği görüldü; `writer` sistem prompt'u tüm cümlelerin `[n]` ile bitmesini zorunlu kılacak şekilde sıkılaştırıldı.
4. **Kıyaslama Veri Setinin Zenginleştirilmesi (`questions.json`):**
   * 12 sorunun tamamı için web kaynaklarından doğrulanan 5'er adet temel bilgi (`key_facts`) eklendi ve değerlendirme bu kriterlerle çalıştırıldı.

### Proposal'dan Farklar
* **API Değişikliği:** Başlangıç önerisinde (proposal) yer alan Anthropic Claude API yerine Google Gemini API (`google-genai` SDK) kullanılmıştır.
* **Model Seçimi ve Nedeni:** Çalıştırmalarda ilk olarak `gemini-3.5-flash-lite` kullanılmış, Free Tier günlük istek kotası dolduğunda ve `503 UNAVAILABLE` / `429 RESOURCE_EXHAUSTED` hatalarıyla karşılaşıldığında aktif kota havuzuna sahip `gemini-3.1-flash-lite` modeline geçilmiştir.

---

## 4. Deney Düzeni
* **Veri Seti:** Farklı alanlardan (hukuk/regülasyon, yapay zekâ sistemleri, enerji/iklim, tıp, kuantum hesaplama) seçilmiş 12 araştırma sorusu ve her biri için 5 doğrulanmış `key_facts` (`questions.json`).
* **Karşılaştırılan Sistemler:**
  * **Multi-agent:** Planner → Searcher → Fact-checker → Writer boru hattı.
  * **Baseline:** Araçsız, tek-prompt Gemini çağrısı (aynı kelime sınırı ve tam URL atıf talimatıyla).
* **Metrikler:**
  * `accuracy`, `completeness`, `source_quality` (1–5 arası): Kör (blind) ve rastgele sıralamalı (`flip`) LLM Hakem (`judge`) puanlaması.
  * `citation_validity` (0.00–1.00): Ajan için rapordaki `[n]` atıflarının alıntısı doğrulanmış bir nota denk gelme oranı; Baseline için raporda geçen URL'lerin `requests.get` ile HTTP `< 400` dönme oranı.

---

## 5. Değerlendirme Sonuçları

### Genel Ortalama Tablosu (`results.md`)

| Metric | Multi-agent | Baseline |
|---|---|---|
| accuracy | 4.50 | 4.92 |
| completeness | 3.25 | 4.58 |
| source_quality | 4.00 | 4.67 |
| citation_validity | 1.00 | 0.50 |

### 12 Soru Bazında Kırılım (`results.json`)

| # | Soru (Özet) | Agent Acc | Base Acc | Agent Comp | Base Comp | Agent SQ | Base SQ | Agent Cit | Base Cit |
|---|---|---|---|---|---|---|---|---|---|
| 1 | EU AI Act risk categories | 5 | 5 | 4 | 5 | 5 | 5 | 1.00 | 0.50 |
| 2 | RAG & failure modes | 4 | 5 | 3 | 5 | 5 | 5 | 1.00 | 0.67 |
| 3 | Evaluating LLM-based agents | 5 | 5 | 3 | 5 | 4 | 3 | 1.00 | 0.80 |
| 4 | Model Context Protocol (MCP) | 5 | 5 | 3 | 4 | 5 | 5 | 1.00 | 0.50 |
| 5 | LLM hallucinations & mitigation | 4 | 5 | 2 | 5 | 3 | 5 | 1.00 | 1.00 |
| 6 | LangGraph vs other frameworks | 5 | 5 | 4 | 5 | 4 | 5 | 1.00 | 0.67 |
| 7 | Solid-state batteries for EVs | 5 | 5 | 3 | 4 | 3 | 5 | 1.00 | 0.25 |
| 8 | Carbon capture methods & maturity | 4 | 5 | 3 | 4 | 2 | 5 | 1.00 | 0.33 |
| 9 | GLP-1 agonists weight loss & side effects | 3 | 5 | 2 | 5 | 4 | 5 | 1.00 | 0.33 |
| 10 | Prompt injection in tool-using agents | 5 | 5 | 3 | 5 | 5 | 5 | 1.00 | 0.67 |
| 11 | Turkey's KVKK vs GDPR | 5 | 4 | 5 | 3 | 4 | 3 | 1.00 | 0.33 |
| 12 | Quantum error correction milestones | 4 | 5 | 4 | 5 | 4 | 5 | 1.00 | 0.00 |

---

## 6. Somut Örnekler (Başarılar ve Başarısızlıklar)

### A. Ajanın Baseline'dan Daha İyi Olduğu Örnekler
1. **Güncel Mevzuat Bilgisi — Soru 11 (KVKK vs GDPR):**
   * **Multi-agent (`accuracy: 5, completeness: 5, citation_validity: 1.00`):** Web araması sayesinde Mart 2024'te yürürlüğe giren **7499 sayılı Kanun** değişikliğini (yeterlilik kararı, standart sözleşmeler/SCC, bağlayıcı şirket kuralları/BCR ve Kuruma bildirim yükümlülüğü) ve **VERBİS** kayıt zorunluluğunu eksiksiz yakaladı.
   * **Baseline (`accuracy: 4, completeness: 3, citation_validity: 0.33`):** 2024 reformlarını atlayıp eski/güncel olmayan çerçeveye göre yorum yaptı, VERBİS'ten hiç bahsetmedi ve verdiği 3 URL'nin 2'si geçersiz çıktı.
2. **Atıf Güvenilirliği — Tüm Sorular (özellikle Soru 7 ve Soru 12):**
   * **Multi-agent:** `save_note` mekanizması sayesinde 12 sorunun tamamında **1.00 (%100)** atıf geçerliliği sağladı; her `[n]` atfı gerçekten indirilen ve içinde alıntısı birebir bulunan bir sayfaya işaret etti.
   * **Baseline:** Ortalama `citation_validity` **0.50**'de kaldı. Örneğin **Soru 12 (Quantum Error Correction)** için ürettiği 3 URL'nin tamamı (`0/3 = 0.00`) açılmadı/geçersiz çıktı; **Soru 7 (Solid-state batteries)** içinse 4 URL'den yalnızca 1'i (`0.25`) çalıştı.

### B. Ajanın Hâlâ Başarısız / Zayıf Kaldığı Örnekler
1. **Eksik Alt-Başlık Odağı — Soru 9 (GLP-1 Agonistleri):**
   * **Gözlem (`accuracy: 3, completeness: 2`):** Soru hem *kilo kaybı etkinliğini (effectiveness)* hem de *yan etkileri* sormasına rağmen Searcher ajanı PubMed/PMC'deki yan etki makalelerine odaklandı; STEP/SURMOUNT klinik çalışmalarındaki %15–20 kilo kaybı oranlarını notlara kaydetmedi. Writer yalnızca notlardaki bilgileri kullanabildiği için rapor tek taraflı (sadece yan etki odaklı) kaldı.
2. **Kapsam Daralması — Soru 5 (LLM Halüsinasyonları) ve Soru 2 (RAG Hata Modları):**
   * **Gözlem (`completeness: 2` ve `3`):** Multi-agent yalnızca `fetch_page` ile çekebildiği sayfalardaki kelimesi kelimesine alıntılarla sınırlı kaldığı için, eğitim-zamanı (RLHF/DPO) veya çıkarım-zamanı (constrained decoding, self-consistency) tekniklerinin tamamını toplayamadı. Baseline ise parametrik hafızasından tüm taksonomiyi eksiksiz özetleyerek `completeness: 5` aldı.
3. **Fact-Checker Tur Limiti ve Etiketleme — Soru 8 (Karbon Yakalama) ve Soru 11 (KVKK):**
   * **Gözlem (`source_quality: 2` - Soru 8):** Fact-checker ajanı `max_turns` sınırına yaklaştığında veya birden çok notu tek seferde incelediğinde bazı notların durumunu güncellemeyi atladı (`(unchecked)` etiketi rapordaki Sources listesinde göründü). Ayrıca TRL (Technology Readiness Level) seviyeleri gibi spesifik teknik detaylar yakalanamadı.

---

## 7. Sınırlılıklar
1. **Alıntı Doğrulama ≠ İddia Doğruluğu:** `save_note` yalnızca alıntının sayfada kelimesi kelimesine geçtiğini garanti eder; kaynağın kendisinin doğru olduğunu veya ajanın `claim` alanına yazdığı özetin alıntıyı çarpıtmadığını matematiksel olarak garanti etmez.
2. **Fact-Checker Bir LLM'dir:** Doğrulama ajanı da aynı LLM'i kullanır; dolayısıyla kaynak otoritesini yanlış değerlendirebilir, tur limiti dolduğunda bazı notları `unchecked` bırakabilir veya çelişkileri gözden kaçırabilir.
3. **Sayfa Çekme (`fetch_page`) Kısıtları:** `requests` + `BeautifulSoup` yalnızca statik HTML sayfalarını okuyabilir. JavaScript ile dinamik yüklenen (SPA) sayfalar, bot korumalı/ücretli (paywall) siteler (örn. bazı akademik yayınevleri) ve PDF dosyaları parse edilemez veya boş döner.
4. **LLM Judge Gürültüsü:** Değerlendirmede kullanılan tek hakem (LLM judge) rastgele sıraya rağmen uzun ve akıcı metinleri (`baseline`) ödüllendirme eğilimindedir; ayrıca `Sources` listesindeki `(unchecked)` veya `(single_source)` gibi dahili durum etiketlerini üslup hatası olarak cezalandırabilmektedir.
5. **Baseline Atıf Metriği Asimetrisi:** `baseline_url_validity` yalnızca verilen URL'nin HTTP `< 400` durum kodu döndürüp döndürmediğini kontrol eder; o sayfanın gerçekten ilgili iddiayı içerip içermediğini doğrulamaz.

---

## 8. Sonuçların Yorumu
* **Doğrulanabilirlik vs. Kapsam Dengesi:** Ajan yalnızca `citation_validity` metriğinde öndedir (**1.00** vs **0.50**); `accuracy` (4.50 vs 4.92), `completeness` (3.25 vs 4.58) ve `source_quality` (4.00 vs 4.67) metriklerinde ise baseline daha yüksek puan almıştır.
* **Kapsam Kaybının Nedeni:** `writer` ajanının yalnızca doğrulanmış kayıtlı notlardan yazması ve `searcher` ajanının alt soru başına 2–4 notla sınırlı kalması nedeniyle doğrulanabilirlik kazanılmış, ancak kapsamdan (`completeness`) ödün verilmiştir.
* **Doğruluk Farkı ve Örneklem Boyutu:** `accuracy` farkı (4.50 vs 4.92) küçüktür ve 12 soruluk örneklemde istatistiksel gürültüye açıktır.
* **Judge Önyargısı:** Değerlendirici (`judge`) modelin ajanla aynı model ailesinden ve küçük bir Flash Lite modeli olması nedeniyle, kendi üslubundaki akıcı ve uzun baseline metinlerini kayırma eğilimi gösterebilmektedir.
* **Atıf Ölçütü Asimetrisi:** Baseline'ın `citation_validity` skoru yalnızca URL'lerin HTTP `< 400` ile açılıp açılmadığını ölçer; kaynağın ilgili iddiayı gerçekten desteklediğini doğrulamaz. Bu nedenle ajanın alıntı-doğrulamalı metriğiyle birebir kıyaslanamaz.
* **Kanıt Sınırı:** Alıntının sayfada kelimesi kelimesine geçmesi iddianın olgusal olarak doğru olduğunu garanti etmez; `fact_checker` da bir LLM olduğu için yanılabilir.

---

## 9. Gelecek Çalışma
1. **Daha Kapsamlı Not Toplama:** `searcher` ajanının alt soru başına topladığı not sayısını ve sayfa okuma derinliğini artırarak `completeness` skorunu yükseltmek.
2. **Bağımsız ve Güçlü Hakem (Judge):** Değerlendirme gürültüsünü ve model ailesi önyargısını azaltmak için ajanlardan farklı ve daha güçlü bir LLM'i hakem olarak kullanmak.
3. **Adil Baseline Kıyaslaması:** Araçsız baseline yerine aynı web arama ve sayfa çekme araçlarına sahip tek-ajanlı bir baseline ile kıyaslama yaparak çok-ajanlı mimarinin net katkısını ölçmek.
