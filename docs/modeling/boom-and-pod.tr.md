# Boom ve Pod

**Boom**, bir boru veya incelen bir kiriştir; örneğin kuyruğu taşır. **Pod**, tek
segmentli, kesitlerden geçirilen bir gövdedir; örneğin motor kaportası. Sayı alanlarına
formül yazılabilir; bkz. [Parametrik Model](../user-guide/parametric-model.md).

## Boom {#boom}

Boomu **Parametreler** sekmesinde düzenlemek için seçin.

### Genel {#general}

| Parametre | Birim | Açıklama |
|---|---|---|
| Ad | — | Bileşenin adı. |
| Tür | — | Bileşen türü. Salt okunur. |
| Yapım | — | **Boru**'nun kesiti uzunluğu boyunca aynıdır. **Loft**, kökten uca doğrusal olarak incelir. |

### Boyutlar {#dimensions}

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| Uzunluk | mm | 500 | Boomun X ekseni boyunca uzunluğu. Aralık 1 ile 20000. |
| Öne Uzama | mm | 0 | **Uzunluk** değerinin, boomun başlangıç noktasının önünde (−X) kalan kısmı. Aralık 0 ile 20000. |
| Arka Uzunluk | mm | 500 | Başlangıç noktasının arkasındaki uzunluk: Uzunluk eksi Öne Uzama. Salt okunur. |

### Kesit {#cross-section}

**Boru** yapımında:

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| Profil | — | Yuvarlak | **Yuvarlak** veya **Kare**. |
| Çap, kare boruda Genişlik | mm | 12 | Dış ölçü. Aralık 1 ile 5000. |
| İç Çap veya İç Genişlik | mm | 10 | Boşluğun ölçüsü, dış ölçüden küçüktür. Dolu çubuk için 0. |

**Loft** yapımında:

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| Kök Çapı | mm | 16 | Ön uçtaki genişlik. Aralık 1 ile 5000. |
| Uç Çapı | mm | 12 | Arka uçtaki genişlik. Aralık 1 ile 5000. |
| Yükseklik / Genişlik Oranı | × | 1.00 | Eliptik kesitin yüksekliğinin genişliğine oranı. Aralık 0.2 ile 5.0. |

### Varsayılan şekil {#default-shape}

| Özellik | Değer |
|---|---|
| Ad | Boom |
| Bağlı Olduğu Parça | İlk taşıyıcı yüzey (açıklığın %35'inde, veterin %50'sinde, alt tarafta **Kanat Yüzeyi** bağlantı noktası), yoksa ilk gövdenin kuyruğu, o da yoksa Araç |
| Simetri | Bağlı olduğu kanatla birlikte simetriği oluşturulur; gövde kuyruğunda Tek; bir şeye bağlı değilse Simetri XZ |
| Kütle | 80 g |
| Yapım | Boru, Yuvarlak, 12 mm dış ve 10 mm iç çap, 500 mm uzunluk |

## Pod {#pod}

Pod, bir gövdenin tek segmenti gibi kesitlerden oluşur;
[profilleri](fuselage.md#section-profiles) ve [uçları](fuselage.md#ends) aynıdır.

Podu **Parametreler** sekmesinde düzenlemek için seçin.

### Genel ve Gövde {#general-and-body}

| Bölüm | Parametre | Açıklama |
|---|---|---|
| **Genel** | Ad, Tür | Bileşenin adı ve salt okunur bileşen türü. |
| **Gövde** | Loft | Kesitler arasında **Yumuşak** veya **Doğrusal** loft. |

### Kesitler {#sections}

**Kesitler** tablosu her kesitin numarasını, **Profil** türünü, **X** konumunu,
**Genişlik** ve **Yükseklik** değerlerini listeler; düğmeleri kesit ekler, çoğaltır,
sırasını değiştirir ve siler (bir podda en az iki kesit kalır). Bir satır seçilince o
istasyon 3B Görüntüleyici'de vurgulanır, tablonun altında **Kesit Yerleşimi** ve
**Kesit Özellikleri** açılır.

### Varsayılan şekil {#default-shape_1}

| Özellik | Değer |
|---|---|
| Ad | Pod |
| Bağlı Olduğu Parça | İlk taşıyıcı yüzey (açıklığın %35'inde, hücum kenarında, alt tarafta **Kanat Yüzeyi** bağlantı noktası), yoksa ilk boomun arka ucu, o da yoksa Araç |
| Simetri | Bağlı olduğu kanatla birlikte simetriği oluşturulur; değilse Tek |
| Kütle | 90 g |
| Loft | Yumuşak |
| Kesitler | X = 0, 55, 205 ve 280 mm'de, çapları 24, 56, 56 ve 16 mm olan dört daire |
