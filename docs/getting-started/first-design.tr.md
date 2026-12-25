# İlk Tasarım

Bu adımlar küçük bir sabit kanatlı uçak oluşturur ve analiz eder. Her adım, değerlerini
bütünüyle anlatan sayfaya bağlantı verir.

```mermaid
flowchart LR
    project["Proje oluşturun"] --> airframe["Gövde ve yüzeyleri<br/>ekleyin"]
    airframe --> propulsion["İtki sistemini ve<br/>kütleleri ekleyin"]
    propulsion --> check["Kütleyi ve ağırlık<br/>merkezini kontrol edin"]
    check --> analyze["Analizleri çalıştırın"]
```

## 1. Proje oluşturma {#1-create-a-project}

**Dosya → Yeni Proje…** seçin ve `.suav` dosyasının kaydedileceği yeri belirleyin. Proje
Gezgini boş bir **Araç** gösterir.

## 2. Gövde ve yüzeyleri ekleme {#2-add-the-airframe}

Araç çubuğunun **Model** grubunda:

[![Bir uçak gövdesi, parçalarının araç çubuğu düğmeleri numaralı](images/airframe.webp)](images/airframe.webp)

1. **Gövde Ekle**'ye tıklayın. Gövde üç dairesel kesitle başlar.
2. **Taşıyıcı Yüzey Ekle**'ye tıklayın. Kanat, kök hücum kenarı gövdenin başlangıç
   noktasında olacak şekilde gövdeye bağlanır. **Yerleşim** sekmesindeki **Konum X** ile
   geriye taşıyın.
3. Kanat seçiliyken **Kontrol Yüzeyi Ekle**'ye tıklayarak içinde bir kanatçık açın.

Her parça varsayılan bir şekille başlar. Onu Proje Gezgini'nde veya 3B Görüntüleyici'de
seçip Özellikler panelinde değiştirin; bkz. [Gövde](../modeling/fuselage.md),
[Taşıyıcı Yüzey](../modeling/lifting-surface.md) ve
[Kontrol Yüzeyi](../modeling/control-surface.md).

!!! tip "İpucu"
    Kuyruk için ikinci bir taşıyıcı yüzey ekleyin ve dikey kuyruk veya V kuyruk yapmak için
    **Dönme X** ile döndürün. Konumlar ve dönmeler
    [Yerleşim ve Bağlama](../modeling/placement.md) sayfasında anlatılır.

## 3. İtki sistemini ve kütleleri ekleme {#3-add-propulsion-and-masses}

[![İtki sistemiyle uçak, parçaların araç çubuğu düğmeleri numaralı](images/propulsion.webp)](images/propulsion.webp)

1. **İtki Ünitesi Ekle**'ye tıklayın. **Yerleşim** sekmesinde onu gövdeye bağlayın ve
   **Bağlantı Noktası** için **Gövde Burnu** veya **Gövde Kuyruğu** seçin. Ardından
   altındaki **Motor** ve **Pervane** öğelerini seçip her birini katalogdan belirleyin.
   Motor, **Motor Türü** belirlenince çizilir.
2. **Batarya Ekle**'ye tıklayın, hücrelerini belirleyin ve **Konum X** ile gövdenin içine
   taşıyın.
3. Alıcı veya kamera gibi geometrisi olmayan öğeler için **Noktasal Kütle Ekle**'ye tıklayın
   ve onları **Yerleşim** sekmeleriyle yerleştirin.

Bkz. [İtki Bileşenleri](../modeling/propulsion-components.md) ve
[Kütle ve Denge](../modeling/mass-balance.md).

## 4. Kütleyi ve ağırlık merkezini kontrol etme {#4-check-mass-and-cg}

[![Uçağın kütlesi ve ağırlık merkezi, numaralı](images/balance.webp)](images/balance.webp)

1. **Araç**'ı seçin.
2. Özellikler paneli toplam kütleyi ve ağırlık merkezini gösterir.
3. Ağırlık merkezi düğmesi onu modelde gösterir.

## 5. Analizleri çalıştırma {#5-run-analyses}

Araç çubuğunun **Analiz** grubundan bir analiz ekleyin, parametrelerini belirleyin ve
**Analizi Çalıştır**'a tıklayın; bkz.
[Analiz ekleme ve çalıştırma](../analyses/index.md#add-and-run-an-analysis).

**Dosya → Kaydet** ile kaydedin; bkz. [Proje Dosyaları](project-files.md).
