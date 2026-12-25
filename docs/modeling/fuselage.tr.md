# Gövde

Gövde, kesitlerden geçirilen bir yüzeydir (loft). Kesitler **segmentler** halinde
gruplanır; her segment kendi içinde, ilk kesitinden son kesitine kadar oluşturulur. Bir
segmentte en az iki kesit gerekir. Sayı alanlarının çoğuna formül yazılabilir; bkz.
[Parametrik Model](../user-guide/parametric-model.md).

<figure>
--8<-- "docs/modeling/images/fuselage.tr.svg"
</figure>

Gövdeyi **Parametreler** sekmesinde düzenlemek için seçin.

## Genel {#general}

| Parametre | Birim | Açıklama |
|---|---|---|
| Ad | — | Bileşenin adı. |
| Tür | — | Bileşen türü. Salt okunur. |

## Segmentler {#segments}

**Segmentler** tablosunda her segment için bir satır vardır.

| Sütun | Açıklama |
|---|---|
| Etiket | Segmentin adı. Düzenlemek için çift tıklayın. |
| Kesitler | Segmentteki kesit sayısı. Salt okunur. |
| Yöntem | **Yumuşak**, kesitlerden yumuşak bir yüzey geçirir. **Doğrusal**, komşu kesitleri düz çizgilerle birleştirir. |

Yumuşak bir yüzey kesitler arasında onları biraz aşabilir; bu yüzden gövde, en geniş
kesitinden biraz daha geniş veya yüksek olabilir.

Tablonun altındaki düğmeler seçili segmentin ardına yeni bir segment ekler, seçili
segmenti çoğaltır, yukarı taşır, aşağı taşır ve siler. **Gövdeyi ölçekle…** (gövdenin
sağ tık menüsünde de **Ölçekle…**), bütün gövdenin uzunluğunu, genişliğini, yüksekliğini
ve köşe yarıçaplarını ölçekler. Yeni bir segmentin X = 0 ve X = 100 mm'de, 100 mm çaplı
iki dairesel kesiti olur. Son kalan segment silinemez.

## Kesitler {#sections}

Kesitlerini listelemek için bir segment seçin. **Kesitler** tablosu her kesitin
numarasını, **Profil** türünü, **X** konumunu, **Genişlik** (Y boyunca) ve **Yükseklik**
(Z boyunca) değerlerini gösterir. Dairenin genişliği ve yüksekliği çapıdır; yamuğun
genişliği geniş kenarıdır, çokgeninkiler köşelerinden ölçülür; nokta için **—**
yazılır. Podun **Kesitler** tablosunda da aynı sütunlar vardır.

Tablonun altındaki düğmeler seçili kesitin ardına yeni bir kesit ekler, seçili kesiti
çoğaltır, yukarı taşır, aşağı taşır ve siler.
Yeni kesit 100 mm'lik bir dairedir. Komşularının ortasına, son kesitin 100 mm arkasına
ya da ilk kesitin 100 mm önüne yerleştirilir. Bir segmentte en az iki kesit kalır.
Seçili kesit 3B Görüntüleyici'de vurgulanır.

Tablonun altındaki **Kesit Yerleşimi** bölümü, seçili kesiti gövdenin eksen takımına
yerleştirir. Profil, kesitin YZ düzlemindedir.

| Parametre | Birim | Açıklama |
|---|---|---|
| Konum X | mm | Kesitin gövde boyunca istasyonu. |
| Konum Y, Z | mm | Profilin merkezi. Kesiti yükseltmek veya alçaltmak için Z'yi kullanın. |
| Dönme X, Y, Z | ° | Kesit düzleminin, merkezi çevresinde dönmesi. |

## Kesit profilleri {#section-profiles}

**Kesit Özellikleri**, seçili kesitin profilini belirler. Şekli **Profil** alanında
seçin. Şekil değişince kesit, yeni şeklin varsayılan boyutuna döner.

<figure>
--8<-- "docs/modeling/images/profiles.tr.svg"
</figure>

| Profil | Parametre | Birim | Açıklama |
|---|---|---|---|
| Nokta | — | — | Burnu veya kuyruğu sivri kapatmak için alanı sıfır olan nokta istasyonu. |
| Daire | Çap | mm | Dairenin çapı. Varsayılan 100. |
| Elips | Genişlik | mm | Y boyunca genişlik. Varsayılan 100. |
| Elips | Yükseklik | mm | Z boyunca yükseklik. Varsayılan 100. |
| Süper Elips | Genişlik, Yükseklik | mm | Y ve Z boyunca dış ölçü. Varsayılan 100 × 100. |
| Süper Elips | Üs | — | \(\lvert y/a \rvert^n + \lvert z/b \rvert^n = 1\) denklemindeki \(n\): 1 eşkenar dörtgen, 2 elips, daha büyüğü köşeleri yuvarlak dikdörtgendir. Aralık 0.1 ile 50. Varsayılan 2. |
| Süper Elips | Üst Üs, Alt Üs | — | Üst (+Z) veya alt (−Z) yarının üssü. Boşsa **Üs** geçerlidir. |
| Dikdörtgen | Genişlik, Yükseklik | mm | Dış ölçü. Varsayılan 100 × 100. |
| Dikdörtgen | Köşe Yarıçapı | mm | Dört köşenin yarıçapı. Varsayılan 0. |
| Yamuk | Üst Genişlik | mm | Üst (+Z) kenarın genişliği. Varsayılan 80. |
| Yamuk | Alt Genişlik | mm | Alt (−Z) kenarın genişliği. Varsayılan 100. |
| Yamuk | Yükseklik | mm | Z boyunca yükseklik. Varsayılan 100. |
| Yamuk | Köşe Yarıçapı | mm | Dört köşenin yarıçapı. Varsayılan 0. |
| Üçgen | Taban Genişliği | mm | Tabanın genişliği. Varsayılan 100. |
| Üçgen | Yükseklik | mm | Z boyunca yükseklik. Varsayılan 100. |
| Üçgen | Yönelim | — | **Yukarı**, tepeyi üste; **Aşağı**, alta koyar. |
| Üçgen | Köşe Yarıçapı | mm | Üç köşenin yarıçapı. Varsayılan 0. |
| Çokgen | Kenar Sayısı | — | Düzgün çokgenin kenar sayısı, 3 ile 12 arası. Varsayılan 6. |
| Çokgen | Yönelim | — | **Köşesi Yukarıda**, üste bir köşe; **Kenarı Yukarıda**, bir kenar koyar. Varsayılan Kenarı Yukarıda. |
| Çokgen | Çap | mm | Bu genişlikteki düzgün çokgenin köşelerinden geçen dairenin çapı. Varsayılan 100. |
| Çokgen | Kenar Uzunluğu | mm | Bu genişlikteki düzgün çokgenin kenar uzunluğu. |
| Çokgen | Genişlik, Yükseklik | mm | Y ve Z boyunca dış ölçü. Varsayılan 100 × 86.6. |
| Çokgen | Köşe Yarıçapı | mm | Bütün köşelerin yarıçapı. Varsayılan 0. |

Çokgen profil, dış ölçüsünün ortasına yerleştirilmiş düzgün bir çokgendir. **Çap** veya
**Kenar Uzunluğu** yazılınca çokgen düzgün olur, **Genişlik** ve **Yükseklik** ona göre
ayarlanır; Çap ve Kenar Uzunluğu yalnızca sayı alır. **Genişlik** veya **Yükseklik**
yazılınca çokgen o eksende uzar; bu ikisine formül de yazılabilir. **Kenar Sayısı** veya
**Yönelim** değişince çap ve uzama korunur. Studio köşe noktalarını bu değerlerden
oluşturur. Çokgenleri köşe noktalarıyla kaydedilmiş projeler, aynı köşe sayısında
(3 ile 12 arası) ve aynı dış ölçüde düzgün bir çokgenle açılır; böyle kalması için
projeyi kaydedin.

Ölçüler negatif olamaz. Her köşe yarıçapı, yanındaki kenarlara sığacak kadarla
sınırlanır.

### Uçlar {#ends}

Bir segmentin ilk ve son kesitlerinde başka alanlar da vardır:

| Parametre | Birim | Ne zaman | Açıklama |
|---|---|---|---|
| Kenar Yuvarlatma | mm | Uç düzse | Ucun kenarını yuvarlatan yarıçap; en çok kesite sığan kadar. |
| Başlangıç Koşulu, Bitiş Koşulu | — | **Yumuşak** bir segmentte **Nokta** kesiti | **Sivri**, sivri bir uçla; **Kubbe**, yuvarlak bir uçla biter. Varsayılan Sivri. |
| Teğet Ağırlığı | — | **Kubbe** | Kubbenin dolgunluğu, 0.05 ile 10 arası. Varsayılan 1. |

## Varsayılan şekil {#default-shape}

Araç çubuğunun **Model** grubu her parçayı bir başlangıç şekliyle oluşturur. Yeni parça
oluşturulunca seçilir. Adı zaten kullanılıyorsa sonuna bir numara eklenir; örneğin
**Fuselage 2**.

| Özellik | Değer |
|---|---|
| Ad | Fuselage |
| Bağlı Olduğu Parça | Araç |
| Kütle | 350 g |
| Segmentler | Bir segment, etiketi `main`, yöntemi Yumuşak |
| Kesitler | X = 0, 140 ve 600 mm'de, çapları 25, 120 ve 35 mm olan üç daire |
