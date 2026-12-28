# Kontrol Yüzeyi

Kontrol yüzeyi, bir taşıyıcı yüzeyin hareketli parçasıdır: kanatçık, flap, irtifa
dümeni, istikamet dümeni, elevon veya ruddervator. Taşıyıcı yüzeyinden, açıklık
boyunca iki konum arasında kesilir ve veter boyunca bir çizgiden menteşelenir. Simetriği
olan bir yüzeyde iki tarafta da oluşturulur.

Düzenlemek için kontrol yüzeyini Proje Gezgini'nde seçin:

![Bir kontrol yüzeyinin Parametreler sekmesi, dört değeri numaralı](images/control-surface.webp){ width="547" }

1. **İşlev** — **Simetri Türü** **Otomatik** iken [simetrik tarafın](#mirrored-side)
   nasıl hareket ettiğini de belirler.
2. **Boyutlandırma Yolu** — hangi değerleri düzenlediğiniz. Soluk olanlar hesaplanır.
3. **Menteşe Türü** — menteşe çizgisinin açıklık boyunca nasıl gittiği.
4. **Yüzey Açısı** — yüzeyi menteşesi çevresinde döndürür.

## Genel {#general}

| Parametre | Birim | Açıklama |
|---|---|---|
| Ad | — | Bileşenin adı. |
| Tür | — | Bileşen türü. Salt okunur. |
| Taşıyıcı Yüzey | — | Kontrol yüzeyinin ait olduğu taşıyıcı yüzey. Salt okunur. |
| İşlev | — | **Kanatçık**, **Flap**, **İrtifa Dümeni**, **İstikamet Dümeni**, **Elevon** veya **Ruddervator**. |

## Kontrol Yüzeyi bölümü {#control-surface-section}

Açıklıktaki konumlar, taşıyıcı yüzeyin kök profilinden Y boyunca ölçülür. Yarım açıklık
\(s\), tek tarafta kök profilinden uç profiline Y uzaklığıdır. Açıklığın oranları "eta"
değerleridir: \(\eta = y / s\).

<figure>
--8<-- "docs/modeling/images/control-surface.tr.svg"
</figure>

| Parametre | Birim | Açıklama |
|---|---|---|
| Boyutlandırma Yolu | — | Hangi değerleri düzenlediğiniz ve taşıyıcı yüzey değişince hangilerinin korunduğu. Aşağıya bakın. |
| Alan | dm² | Kontrol yüzeyinin tek taraftaki alanı: 3B modelin kestiği menteşe çizgisinin arkası, açıklık boyunca toplanır. |
| Alan Oranı | % | Alanın, taşıyıcı yüzeyin tek tarafına (bölüm yamuklarının toplamına) oranı. Salt okunur. |
| Açıklık Başlangıcı | mm | İçteki uç, kök profilinden ölçülür. |
| Açıklık Bitişi | mm | Dıştaki uç, kök profilinden ölçülür. |
| Açıklık Uzunluğu | mm | Açıklık Bitişi eksi Açıklık Başlangıcı. Salt okunur. |
| Başlangıç η | — | Açıklık Başlangıcı'nın \(s\) değerine oranı. |
| Bitiş η | — | Açıklık Bitişi'nin \(s\) değerine oranı. |
| Veter Oranı | c | Kontrol yüzeyi derinliğinin, taşıyıcı yüzeyin veterine oranı; bkz. **Menteşe Türü**. |
| Kontrol Yüzeyi Veteri | mm | Kontrol yüzeyinin menteşeden firar kenarına derinliği. Hesaplanıyorsa açıklık boyunca ortalaması. |
| Menteşe Türü | — | Menteşe çizgisinin açıklık boyunca nasıl gittiği: **Sabit %c**, **Sabit Veter** veya **Sabit Ok Açısı**. Aşağıya bakın. |
| Menteşe Ok Açısı | ° | Menteşe çizgisinin ok açısı, −85° ile 85° arası. **Sabit Ok Açısı** türünde düzenlenir, diğerlerinde hesaplanır. 0°, Y eksenine paralel bir menteşe verir. |
| Yüzey Açısı | ° | Yüzeyin menteşesi çevresindeki açısı, −90° ile 90° arası. Döndürülmemiş bir yüzeyde pozitif değer firar kenarını aşağı (−Z) indirir. |
| Simetri Türü | — | Simetrik tarafın nasıl hareket ettiği: **Otomatik**, **Antisimetrik**, **Simetrik** veya **Yok**. Bkz. [Simetrik taraf](#mirrored-side). |

Düzenlenebilen değerler **Boyutlandırma Yolu** seçimine bağlıdır:

| Boyutlandırma Yolu | Düzenlenen değerler | Taşıyıcı yüzey değişince korunan |
|---|---|---|
| Oran | Başlangıç η, Bitiş η, Veter Oranı | Eta değerleri ve veter oranı. |
| Boyut | Açıklık Başlangıcı, Açıklık Bitişi, Kontrol Yüzeyi Veteri | mm cinsinden açıklıktaki konumlar ve veter. |
| Alan + Veter | Alan, Açıklık Başlangıcı, Veter Oranı | Düzenlenen değerler. Açıklık Bitişi onları izler. Yüzeye sığmayan bir Alan kabul edilmez. |
| Alan + Açıklık | Alan, Açıklık Başlangıcı, Açıklık Bitişi | Düzenlenen değerler. Veter Oranı, 0.02 ile 0.95 arasında onları izler; bunun dışına çıkaran bir Alan kabul edilmez. |

Seçim değişince, artık düzenlenmeyen değerlerin formülleri silinir. Kontrol yüzeyi
başlangıcının ötesinde ve taşıyıcı yüzeyin yarım açıklığı içinde bitmelidir.

| Menteşe Türü | Menteşe çizgisi |
|---|---|
| Sabit %c | Bulunduğu yerdeki veterin hep aynı oranında kalır: **Veter Oranı** ya da **Kontrol Yüzeyi Veteri** bölü kök veteri. |
| Sabit Veter | Bulunduğu yerdeki firar kenarının hep aynı derinlik kadar önünde kalır: **Kontrol Yüzeyi Veteri** ya da kök veterinin **Veter Oranı** kadarı. |
| Sabit Ok Açısı | **Menteşe Ok Açısı** ile giden düz bir çizgi. Taşıyıcı yüzeyin kökünde o derinliktedir. |

Bütün türlerde menteşe, bulunduğu yerdeki veterin %5'i ile %95'i arasında kalır.

## Simetrik taraf {#mirrored-side}

**Simetri Türü**, simetrik tarafın 3B Görüntüleyici'de ve
[aerodinamik modelde](../analyses/aerodynamics.md#geometry-conversion) nasıl hareket
ettiğini belirler:

| Simetri Türü | Simetrik taraf |
|---|---|
| Otomatik | Kanatçık ve elevonda ters yönde, diğerlerinde aynı yönde. |
| Antisimetrik | Ters yönde. |
| Simetrik | Aynı yönde. |
| Yok | Kontrol yüzeyi yok. |

## Varsayılan şekil {#default-shape}

Araç çubuğunun **Model** grubu her parçayı bir başlangıç şekliyle oluşturur. Yeni parça
oluşturulunca seçilir. Adı zaten kullanılıyorsa sonuna bir numara eklenir; örneğin
**Fuselage 2**.

Düğme, bir taşıyıcı yüzey seçiliyken etkindir.

| Özellik | Değer |
|---|---|
| Ad | Control Surface |
| Taşıyıcı Yüzey | Seçili taşıyıcı yüzey |
| Kütle | 25 g |
| İşlev | Kanatçık |
| Boyutlandırma Yolu | Oran |
| Başlangıç η, Bitiş η | 0.40, 0.85 |
| Veter Oranı | 0.25 |
| Menteşe Türü | Sabit %c |
| Yüzey Açısı | 0° |
| Simetri Türü | Otomatik |

Bir taşıyıcı yüzeyin sağ tık menüsündeki **Ekle → Kontrol Yüzeyi**, böyle bir kanatçık
oluşturur; adı **Control Surface**, **Control Surface 2** diye gider.
