# Kütle ve denge

Setuav Studio, uçağın toplam kütlesini, ağırlık merkezini (CG) ve atalet tensörünü
bulmak için bütün bileşenlerin kütlelerini toplar. Bu sayfa kütlelerin nereden
geldiğini, nasıl birleştirildiğini ve sonuçların nerede gösterilip kullanıldığını
anlatır.

## Kütleler nereden gelir {#where-masses-come-from}

Her bileşenin gram olarak girilen veya türetilen tek bir kütlesi vardır. Kütlesi
olmayan veya sıfır olan bir bileşen hesaba katılmaz.

| Bileşen | Kütle |
|---|---|
| Gövde, Taşıyıcı Yüzey, Kontrol Yüzeyi, Boom, Pod | Bileşenin **Kütle** sekmesindeki **Kütle**. Yeni gövdeler, taşıyıcı yüzeyler, kontrol yüzeyleri, boomlar ve podlar 350 g, 250 g, 25 g, 80 g ve 90 g ile başlar. |
| İtki Ünitesi | **Kütle [Motor + Pervane]**: motorun **Kütle** değeri ile pervanenin **Kütle** değerinin toplamı. Katalogdan motor seçince kütlesi doldurulur. Katalogda pervane kütlesi yoktur; pervanenizinkini girin. Toplam, bir değer değişince, onu bir formül değiştirse de, güncellenir. |
| Batarya | **Hücre Özellikleri** altındaki **Paket Kütlesi** alanı. **Paket Kütlesi** boşsa kütle, kimyadan, seri ve paralel sayılarından ve hücre kapasitesinden türetilir. Bunlardan biri değişince, bir formülle değişse de, güncellenir. |
| Noktasal Kütle | **Parametreler** kısmının başındaki **Kütle**. Yeni noktasal kütleler 50 g ile başlar. |

Bir noktasal kütlenin **Kütle** alanına formül yazılabilir; örneğin `payload_mass` adlı
bir sabit için `=payload_mass`. Bkz.
[Parametrik model](../user-guide/parametric-model.md).

## Noktasal Kütle {#point-mass}

Noktasal kütle, alıcı, kamera veya denge ağırlığı gibi geometrisi olmayan bir öğeyi
temsil eder.

Araç çubuğunun **Model** grubunda **Noktasal Kütle Ekle** düğmesine tıklayın. Studio,
aracın başlangıç noktasına **Point Mass** (sonra **Point Mass 2** ve devamı) adlı bir
noktasal kütle ekler ve onu seçer.

| Sekme | Alan | Birim |
|---|---|---|
| **Parametreler** | **Ad** | — |
| **Parametreler** | **Tür** (salt okunur) | — |
| **Parametreler** | **Kütle** | kütle, g olarak saklanır |
| **Yerleşim** | **Bağlı Olduğu Parça** | — |
| **Yerleşim** | **Konum** X, Y, Z | uzunluk, mm olarak saklanır |
| **Yerleşim** | **Dönme** X, Y, Z | açı, derece olarak saklanır |

Noktasal kütlenin zarfı yoktur; bu yüzden **Kütle** sekmesinde yerel bir ağırlık merkezi
vermedikçe CG'si kendi konumundadır.

Alanlar **Düzen → Ayarlar** penceresinde seçilen gösterim birimleriyle gösterilir.

## Kütle sekmesi {#the-mass-tab}

Kendi kütlesi olan her bileşenin Özellikler panelinde bir **Kütle** sekmesi vardır
(**Uç Kapağı** ve **Kök Uzantısı** gibi yalnızca geometri olan alt parçalar taşıyıcı
yüzeyleriyle birlikte taşınır ve tartılır):

| Kısım | Alanlar | Birim |
|---|---|---|
| **Kütle** | **Bileşen**, **Kütle**, **Alt Parçalarla Toplam** (salt okunur, yalnızca kontrol yüzeyi olan bir bileşende) | g |
| **Yerel Ağırlık Merkezi** | **Konum** X, Y, Z | mm, bileşenin kendi eksen takımında |
| **Atalet Tensörü** | **Momentler** IXX, IYY, IZZ; **Çarpımlar** IXY, IXZ, IYZ | kg·m², bileşenin CG'sine göre |

Sekme, kullanılan değerleri gösterir:

- **Yerel Ağırlık Merkezi** — her eksende, varsa saklanan değer; yoksa zarfın geometrik
  merkezi; o da yoksa başlangıç noktası.
- **Atalet Tensörü** — her terimde, varsa saklanan değer; yoksa zarfın birim kütle başına
  ataletinin bileşenin kütlesiyle çarpımı; o da yoksa sıfır.

Gövde, taşıyıcı yüzey, kontrol yüzeyi, boom veya podun zarfı geometrisinden hesaplanır;
bu yüzden CG'si ve ataleti şekli izler. Gövde, boom veya pod kabuk sayılır: kütlesi, 3B
görünümde gördüğünüz yüzeye ve kapalı uçlarına eşit yayılır. Taşıyıcı yüzey veya kontrol
yüzeyi dolu cisim sayılır.

**Kütle** sekmesinde bir alanı düzenleyince Studio yalnızca o değeri bileşende saklar;
bu değer sadece o alanda zarfın değerinin yerine geçer, diğer alanlar şekli izlemeyi
sürdürür. Her alana formül yazılabilir; formül saklanır ve kullandığı sabitler değişince
yeniden hesaplanır.

Bir itki ünitesinin veya bataryanın kütlesi parametrelerinden türetilir; bu yüzden bu
sekmedeki **Kütle** alanı salt okunurdur. Bunun yerine motor, pervane veya paket
değerlerini değiştirin.

Kontrol yüzeyi olan bir taşıyıcı yüzeyde alanlar yüzeyin kendi değerlerini tutar; salt
okunur **Alt Parçalarla Toplam** satırı, yüzeyin ve kontrol yüzeylerinin toplam kütlesini
gösterir.

## Birleştirme {#aggregation}

Studio, kütlesi sıfırdan büyük olan bütün bileşenleri birleştirir. Sonuçlar aracın eksen
takımındadır: kütle kg, CG m, atalet kg·m² olarak.

### Bileşenin CG'si {#component-cg}

\(i\) bileşeninin araç eksen takımındaki CG'si şudur:

\[
\mathbf{r}_i = \mathbf{p}_i + R_i\,\mathbf{c}_i
\]

Burada \(\mathbf{p}_i\) bileşenin başlangıç noktasının konumu, \(R_i\) dönmesi,
\(\mathbf{c}_i\) yerel CG'sidir. Konum ve dönme, araca kadar **Bağlı Olduğu Parça**
zincirini izler. Dönme, sapma–yunuslama–yuvarlanma sırasını kullanır:

\[
R = R_z(\psi)\,R_y(\theta)\,R_x(\phi)
\]

Simetriği alınan bir bileşen (bkz. [Simetri](placement.md#mirroring)) iki kopyayı birden
temsil eder. CG'si, simetrisinin alındığı araç düzlemine yerleştirilir: Simetri XZ için
\(r_{i,y} = 0\). Aynısı, **Simetri Türü** **Yok** olmadıkça, simetriği alınan bir taşıyıcı
yüzeydeki kontrol yüzeyi için de geçerlidir. Kütle ikiye katlanmaz; yani simetriği alınan
bir bileşenin kütlesi iki kopyanın toplam kütlesidir. Simetriği alınan bir itki ünitesinin
kütlesi zaten ikisinin kütlesidir. Simetriği alınan bir bileşene bağlı batarya veya
noktasal kütle, kopyası olmayan tek bir öğedir ama kütlesi aynı şekilde yerleştirilir.
Atalet tensörü bu CG'ye göre alınır ve iki kopyayı da kapsar: simetri düzlemine
uzaklıkları, düzlemin içindeki iki eksen etrafındaki momentlere eklenir; düzleme dik
eksenle olan atalet çarpımları sıfırdır. Simetri XZ için uzaklık IXX ve IZZ'ye eklenir,
IXY ve IYZ sıfır olur.

### Toplam kütle ve CG {#total-mass-and-cg}

\[
M = \sum_i m_i
\qquad
\mathbf{r}_{cg} = \frac{1}{M} \sum_i m_i\,\mathbf{r}_i
\]

### Atalet {#inertia}

Her bileşenin tensörü araç eksen takımına döndürülür ve paralel eksen teoremiyle uçağın
CG'sine taşınır:

\[
I_{cg} = \sum_i \left( R_i\,I_i\,R_i^{\mathsf{T}}
+ m_i \left( \lVert \mathbf{d}_i \rVert^2 E - \mathbf{d}_i\,\mathbf{d}_i^{\mathsf{T}} \right) \right),
\qquad
\mathbf{d}_i = \mathbf{r}_i - \mathbf{r}_{cg}
\]

Burada \(E\) birim matristir. Bir tensör, atalet çarpımları pozitif değerler olacak
şekilde yazılır:

\[
I = \begin{bmatrix}
I_{xx} & -I_{xy} & -I_{xz} \\
-I_{xy} & I_{yy} & -I_{yz} \\
-I_{xz} & -I_{yz} & I_{zz}
\end{bmatrix}
\]

Araç düğümü uçağın atalet tensörünü göstermez. Eklentiler toplam kütleyi, CG'yi ve ataleti
`StudioAPI.get_aircraft_mass_properties()` ile okur.

## Araç özellikleri {#vehicle-properties}

Proje Gezgini'nde **Araç** öğesini seçin. Özellikler paneli şunları gösterir:

| Özellik | Anlamı |
|---|---|
| **Bileşenler** | Projedeki bileşenlerin sayısı. |
| **Toplam Kütle** | \(M\), kütlenin gösterim biriminde. |
| **Ağırlık Merkezi X**, **Ağırlık Merkezi Y**, **Ağırlık Merkezi Z** | \(\mathbf{r}_{cg}\), uzunluğun gösterim biriminde. |

Değerler salt okunurdur ve projedeki her değişiklikten sonra güncellenir.

## 3B Görüntüleyici'de CG işareti {#cg-marker-in-the-3d-viewer}

3B Görüntüleyici'nin altındaki çubukta bulunan **Ağırlık Merkezini Göster** düğmesi,
**Ağırlık Merkezi** katmanını gösterir veya gizler.

- Uçağın CG'si, altın renkli halkası olan altın renkli bir nokta ile X, Y ve Z boyunca
  kırmızı, yeşil ve mavi çizgiler olarak çizilir. Toplam kütle sıfırken çizilmez.
- Bir bileşenin **Kütle** sekmesi açıkken o bileşenin CG'si, renkli eksen çizgileri olan
  daha küçük bir altın renkli nokta olarak çizilir. Simetriği alınan bir bileşende işaret
  simetri düzlemindedir ve bir çizgi iki kopyanın CG'lerini birleştirir.

## Analizlerde kullanımı {#use-in-analyses}

- **Uçuş Performansı**, toplam kütleye **Faydalı Yük** parametresini (g), yani
  bileşenlerin kütlelerine ek olarak taşınan kütleyi ekler. Bu toplam sıfırsa analiz
  hatayla durur.
- Aerodinamik analizler momentleri uçağın CG'sine göre alır. Toplam kütle sıfırsa bunun
  yerine en büyük taşıyıcı yüzeyin kökünün çeyrek veterini kullanır.

Bkz. [Uçuş Performansı](../analyses/flight-performance.md),
[Aerodinamik](../analyses/aerodynamics.md) ve [Yerleşim ve Bağlama](placement.md).
