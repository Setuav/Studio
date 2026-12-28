# Analizler

Analiz, projede saklanan bir parametre kümesi ve son çalıştırmanın sonucudur. Hangi
eklentiden gelirse gelsin her analiz aynı şekilde çalışır.

```mermaid
flowchart LR
    add["Araç çubuğundan ekleyin"] --> set["Parametreleri<br/>Özellikler'de ayarlayın"]
    set --> run["Analizi Çalıştır"]
    run --> res["Analizin altında<br/>tablolar ve grafikler"]
    res -->|modeli veya parametreleri değiştirin| set
```

## Analiz türleri {#available-analyses}

| Grup | Analiz | Hesapladığı |
|---|---|---|
| [Aerodinamik](aerodynamics.md) | Alfa Taraması | Bir hücum açısı aralığında taşıma, sürükleme ve yunuslama momenti ile statik marj. |
| | Beta Taraması | Bir yana kayış aralığında yan kuvvet, yuvarlanma ve sapma momentleri. |
| | Kontrol Yüzeyi Açısı | Bir kontrol yüzeyinin açı aralığında kuvvetler ve momentler. |
| | Aerodinamik Çalışma Noktası | Tek bir uçuş koşulunda kuvvetler, momentler, katsayılar ve statik marj. |
| [İtki](propulsion.md) | Gaz Taraması | Gaz aralığında itki, akım, güç ve verimler. |
| | Hava Hızı Taraması | Tek bir gazda, bir hava hızı aralığında aynı büyüklükler. |
| | İtki Çalışma Noktası | Tek bir gaz ve hava hızında güç aktarımı. |
| [Uçuş Performansı](flight-performance.md) | Uçuş Performansı | Düz uçuş zarfı: güç, tırmanış, uçuş süresi ve menzil. |

İki araç projenin analizlerinden ayrı çalışır: **Araçlar → Aerodinamik → Kanat Profili
Analizi** tek bir kanat profilini analiz eder, **Araçlar → Elektrikli İtki → Bileşen
Veritabanı** motor ve pervane kataloğunu açar.

## Analiz ekleme ve çalıştırma {#add-and-run-an-analysis}

[![Bir Uçuş Performansı analizi, adımları numaralı](images/analysis.webp)](images/analysis.webp)

1. Araç çubuğunun **Analiz** grubunda bir analiz düğmesine tıklayın. Analiz, Proje
   Gezgini'nde **Analizler** altında görünür, adı kullanılıyorsa numaralanır ve geçerli
   analiz olur. Tasarımda analizin gerektirdiği bir şey eksikse düğmesi devre dışıdır:
   aerodinamik ve uçuş performansı analizleri taşıyıcı yüzey, Kontrol Yüzeyi Açısı ayrıca
   kontrol yüzeyi, itki analizleri itki ünitesi ve batarya gerektirir.
2. Parametrelerini Özellikler panelinde ayarlayın. Diğer sayı alanları gibi bunlara da
   formül yazılabilir; bkz. [Parametrik Model](../user-guide/parametric-model.md).
3. Araç çubuğunda **Analizi Çalıştır** düğmesine tıklayın ya da analize sağ tıklayıp
   **Analizi Çalıştır** seçin. Araç çubuğundaki düğme geçerli analizi çalıştırır.
4. Biten bir çalıştırmanın analizin altına eklediği **Tablolar** ve **Grafikler**'i açın.

Durum çubuğu başlangıcı, bitişi ve hataları bildirir; analiz çalışırken bir ilerleme çubuğu ve
iptal düğmesi gösterir. Görev Yöneticisi (**Ctrl+T**) çalışan ve tamamlanan bütün analizleri
listeler ve onları iptal edebilir.

!!! note
    Bir analiz, modeli başladığı andaki haliyle değerlendirir. Uçağı değiştirdikten sonra
    sonuçları güncellemek için analizi yeniden çalıştırın.

## Sonuçlar {#results}

Sonuçlar projeyle birlikte kaydedilir.

- **Tablolar**, hesaplanan her noktayı birimiyle listeler. **Tablolar** öğesine tıklamak (veya
  sağ tıklayıp **Bütün Tabloları Aç** seçmek) analizin bütün tablolarını tek sekmede alt alta
  açar; tek bir tabloya tıklamak onu kendi sekmesinde açar. **CSV Olarak Aktar** bir tabloyu
  kaydeder.
- **Grafikler**, bir tablonun sütunlarını çizer. **Grafikler** öğesine tıklamak (veya sağ
  tıklayıp **Bütün Grafikleri Aç** seçmek) analizin bütün grafiklerini tek sekmede 2×3 ızgara
  olarak birlikte açar; tek bir grafiğe tıklamak onu kendi sekmesinde açar. Bir tablonun
  istediğiniz sütunlarından grafik oluşturan **Grafik Ekle…** için **Grafikler** öğesine sağ
  tıklayın.
- Analizi seçince Özellikler panelinde görünen **Sonuç Özeti**, en yüksek taşıma katsayısı veya
  en uzun menzil gibi, çalıştırmanın başlıca değerlerini listeler.

[![Bir Uçuş Performansı analizinin grafikleri](images/plots.webp)](images/plots.webp)

[![Bir Uçuş Performansı analizinin zarf tablosu](images/tables.webp)](images/tables.webp)

!!! warning "Özetteki notlar"
    Bir özet, bir veya daha çok **Not** satırıyla bitebilir. Bunlar çalıştırmanın doğruluğunu
    etkileyen bir sınırını belirtir; örneğin aerodinamik modelin bölmek zorunda kaldığı,
    simetriği alınan bir yüzey. Sayıları kullanmadan önce bunları okuyun.

Fiziksel büyüklüğü olan değerler, **Düzen → Ayarlar → Birimler** sayfasında seçilen gösterim
birimlerini izler. Oradaki **Hassasiyet**, sonuçların kaç anlamlı basamakla gösterileceğini
belirler: 4, 5, 6 veya hepsi. Yalnızca gösterileni değiştirir: sonuç bütün basamaklarıyla
saklanır ve CSV'ye öyle aktarılır.
