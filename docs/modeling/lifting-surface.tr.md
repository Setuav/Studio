# Taşıyıcı Yüzey

Taşıyıcı yüzey bir kanat, kuyruk veya stabilizedir. **Kök profili** ile başlayan bir
**bölümler** zinciridir. Her bölümün açıklığı, ok açısı, dihedrali, burulması ve bir
**uç profili** (veter ve kanat profili) vardır. Bir bölümün kök profili, ondan önceki
bölümün uç profilidir. Studio yüzeyin profil istasyonlarını bu zincirden oluşturur;
planform değerleri ve toplam açılar bunlardan ölçülür.

Yüzeyi **Parametreler** sekmesinde düzenlemek için seçin:

![Bir taşıyıcı yüzeyin Parametreler sekmesi, bölümleri numaralı](images/lifting-surface.webp){ width="535" }

1. [**Bölümler**](#sections) — tablonun altında düzenlemek için **Bütün Yüzey**'i veya
   bir [bölümü](#selected-section) seçin.
2. Bölümü ikiye bölme, yeni bölüm ekleme veya silme.
3. [**Planform**](#planform) — bütün yüzeyin boyutu.
4. İşaretli değer belirleyendir, onu siz düzenlersiniz. Yeşil olan bir formülden gelir.
5. [**Açılar**](#angles) — kökten uca.
6. [**Profil Biçimlendirme**](#airfoil-shaping) — yüzeyin bütün kanat profilleri için.

Uç kapağı, kök uzantısı ve kontrol yüzeyleri, Proje Gezgini'nde yüzeyin altında duran
ayrı bileşenlerdir. Bir bölümün açıklığını veya veterini sıfır ya da daha küçük yapacak
bir düzenleme kabul edilmez; nedenini durum çubuğu söyler. Kanat profillerini
[Kanat Profilleri](airfoils.md), yüzeyden kesilen kontrol yüzeylerini
[Kontrol Yüzeyi](control-surface.md) sayfası anlatır.

## Genel {#general}

| Parametre | Birim | Açıklama |
|---|---|---|
| Ad | — | Bileşenin adı. |
| Tür | — | Bileşen türü. Salt okunur. |

Yüzeyin simetrik bir yarısının olup olmayacağı, Yerleşim sekmesindeki **Simetri** ile
seçilir (bkz. [Simetri](placement.md#mirroring)). XZ'ye göre simetriği olan yüzeyin bir
sol, bir sağ yarısı vardır; dikey stabilize için **Tek** seçin. V kuyruk, dihedrali
büyük ve XZ'ye göre simetriği olan bir yüzeydir; kontrol yüzeyinin işlevi olarak
**Ruddervator** kullanın.

## Bölümler {#sections}

**Bölümler** tablosunda ilk satırda **Bütün Yüzey**, ardından kökten uca **Bölüm 1**,
**Bölüm 2**, … listelenir: **Öğe**, **Açıklık** (dihedral eğimi boyunca değil, Y boyunca
uzunluk), **Kök** (kök veteri) ve **Uç** (uç veteri). Seçili satır tablonun altında
düzenlenir.

Tablonun altındaki düğmeler:

- **Seçili bölümü ikiye böler**: bölümü açıklığının ortasından ayırır. Her yarı,
  burulmanın yarısını alır. Aradaki yeni istasyonun veteri iki veterin ortalaması, kanat
  profili bölümün kök profili olur. Açıklığı, burulması, alanı, sivrilme oranı veya
  açıklık oranı formülle verilmiş bir bölüm ikiye bölünemez.
- **Uca bağlı yeni bir bölüm ekler**: uçtaki bölümün ok açısını, dihedralini,
  burulmasını ve kanat profilini sürdürür; açıklığı onun açıklığının 0.8 katı, uç veteri
  onun uç veterinin 0.7 katıdır.
- **Seçili bölümü siler**: sonraki bölümleri içeri taşır. Bir yüzeyde en az bir bölüm
  kalır.

Seçili bölüm 3B Görüntüleyici'de vurgulanır; **Bütün Yüzey** seçilince vurgu kalkar.

## Seçili bölüm {#selected-section}

**Bölüm 1**, **Bölüm 2**, … seçilince tablonun altında o bölümün parametreleri görünür.
İlki, altı değerden üçünün belirleyen olduğu planform tablosudur: **Açıklık**, **Kök
Veteri**, **Uç Veteri**, **Alan**, **Sivrilme Oranı** ve **Açıklık Oranı**. Bir değeri
belirleyen yapmak için adının önündeki kutuyu işaretleyin; bölümü birbirinden bağımsız
üç değer belirler (birbirine bağlı **Kök Veteri + Uç Veteri + Sivrilme Oranı** ve
**Açıklık + Alan + Açıklık Oranı** üçlülerinin üçü birden işaretlenemez). Varsayılan
belirleyenler **Açıklık**, **Kök Veteri** ve **Uç Veteri**'dir.

**Bölüm 1**'in **Kök Veteri**, taşıyıcı yüzeyin kök veterini düzenler; **Bölüm 2** ve
sonrakilerde önceki bölümün ucuyla ortak olan veteri düzenler (önceki bölümdeki bir
formül o uç veterini belirliyorsa kabul edilmez).

| Parametre | Birim | Açıklama |
|---|---|---|
| Açıklık | mm | Bölümün Y boyunca uzunluğu. |
| Kök Veteri | mm | Bölümün kök profilinin veteri (Bölüm 1'den sonrakilerde önceki bölümün ucuyla ortaktır). |
| Uç Veteri | mm | Bölümün uç profilinin veteri. |
| Alan | dm² | Bölümün tek taraftaki alanı, \(b_s (c_r + c_t)/2\). |
| Sivrilme Oranı | — | Uç veterinin, bölümün kök veterine oranı. |
| Açıklık Oranı | — | \(b_s^2\) bölü bölümün alanı. |

Bir belirleyene yazılan değer, diğer iki belirleyeni koruyarak bölümün açıklığını ve
veterlerini hemen değiştirir. **Açıklık**, **Kök Veteri** veya **Uç Veteri** alanındaki
formül o değerde saklanır; **Alan**, **Sivrilme Oranı** veya **Açıklık Oranı** alanındaki
formül bölümde saklanır ve değeri her değiştiğinde bölümü günceller. Bir belirleyenin
işareti kalkınca formülü silinir; belirleyen değişikliği, bağımsız üç değer işaretlenince
kaydedilir.

İkinci tabloda bölümün açıları vardır:

| Parametre | Birim | Açıklama |
|---|---|---|
| Ok Açısı | ° | Bölümün, yüzeyin **Ok Açısı Referansı** çizgisinde ölçülen ok açısı. Pozitif değer ucu geriye taşır. |
| Dihedral | ° | Bölümün dihedrali. Pozitif değer ucu yükseltir. |
| Burulma | ° | Bölümün kökünden ucuna oturma açısındaki değişim, yüzeyin **Burulma Referansı** çevresinde. Pozitif değer hücum kenarını kaldırır. Burulmalar kökten uca toplanır. |

Üçüncü tabloda kanat profilleri vardır:

| Parametre | Birim | Açıklama |
|---|---|---|
| Kök Kanat Profili | — | Bölümün kök profilinin kanat profili. Bölüm 1'den sonrakilerde önceki bölümün uç kanat profiliyle ortaktır; düzenlenince ikisi de değişir. |
| Uç Kanat Profili | — | Bölümün uç profilinin kanat profili. |

Bir NACA kodu veya kanat profili adı yazın, **Seç** ile birini seçin ya da bir `.dat`
dosyası yükleyin; bkz. [Kanat profili seçme](airfoils.md#choosing-an-airfoil).

## Planform {#planform}

Bütün yüzeyin planformunu, açılarını ve profil biçimlendirmesini düzenlemek için **Bütün
Yüzey**'i seçin.

XZ'ye göre simetriği olan bir yüzeyde, Yerleşim sekmesindeki Konum Y iki yarıyı da
simetri düzleminden uzaklaştırır. Aralarındaki boşluk açıklığa ve alana katılır (aşağıya
bakın).

**Planform** tablosu bütün yüzey için sekiz değer gösterir. Bir değeri belirleyen yapmak
için adının önündeki kutuyu işaretleyin; en çok üçü işaretlenebilir. Belirleyenler
düzenlenebilir; diğerleri hesaplanır ve salt okunurdur.

| Parametre | Birim | Açıklama |
|---|---|---|
| Planform Alanı | dm² | Alan \(S\). Aşağıya bakın. |
| Açıklık | mm | Açıklık \(b\). XZ'ye göre simetriği olan yüzeyde uçtan uca. |
| Açıklık Oranı | — | \(b^2 / S\). |
| Sivrilme Oranı | — | Uç veterinin kök veterine oranı. |
| Kök Veteri | mm | Kök profilinin veteri \(c_r\). |
| Uç Veteri | mm | Son uç profilinin veteri \(c_t\). |
| Ortalama Veter | mm | Tek taraftaki alan bölü \(b_p\): \(S_p / b_p\). |
| MAC | mm | Ortalama aerodinamik veter: bölümlerin MAC değerlerinin alana göre ağırlıklı ortalaması; veteri \(c_0\)'dan \(c_1\)'e değişen bölüm için \(\tfrac{2}{3}\left(c_0 + c_1 - \dfrac{c_0 c_1}{c_0 + c_1}\right)\). XZ'ye göre simetriği olan yüzeyde ortadaki şerit \(c_r\) veteriyle sayılır. |

<figure>
--8<-- "docs/modeling/images/planform.tr.svg"
</figure>

Alan bütün bölümlerin toplamıdır; yani birkaç bölümlü bir yüzeyin alanı, kök veterinden
uç veterine düz sivrilen tek bir parçanınki değil, gerçek alanıdır. \(b_p\) bölüm
açıklıklarının toplamı, \(S_p\) bölüm alanlarının (\((c_0 + c_1)/2 \cdot \text{span}\))
toplamı ve \(y_0\), neye bağlı olursa olsun bileşenin kökünün araçtaki Y değeri olmak
üzere:

| Yüzey | Açıklık | Alan |
|---|---|---|
| Tek | \(b = b_p\) | \(S = S_p\) |
| XZ'ye göre simetrik | \(b = 2(b_p + \lvert y_0 \rvert)\) | \(S = 2 S_p + 2\lvert y_0 \rvert c_r\) |

Planform Alanı, Açıklık Oranı, Ortalama Veter veya MAC belirleyen olunca bölümler,
yüzeyin kendisi o değere gelene kadar değişir.

Varsayılan belirleyenler **Açıklık**, **Kök Veteri** ve **Uç Veteri**'dir. Bir
belirleyene sayı yazınca bölümler hemen değişir: açıklık, bölümlere kendi açıklıkları
oranında dağıtılır; içteki veterler kök ve uç veterleri arasındaki yerlerini korur.
Formül yazınca Studio onu planformda saklar ve değeri her değiştiğinde bölümleri
değiştirir. Bir belirleyenin işareti kalkınca formülü silinir. Planformdaki bir formül,
bir bölümde kendi formülü olan bir değeri değiştiremez; Studio böyle bir düzenlemeyi
kabul etmez.

## Açılar {#angles}

**Açılar** bölümü, bütün yüzeyin kökten uca açılarını gösterir.

| Parametre | Birim | Açıklama |
|---|---|---|
| Ok Açısı | ° | Kök profilinden uç profiline, **Ok Açısı Referansı** çizgisindeki ok açısı. |
| Ok Açısı Referansı | — | Ok açısının ölçüldüğü veter çizgisi: **Hücum Kenarı (%0)**, **Çeyrek Veter (%25 MAC)**, **Yarım Veter (%50)** veya **Firar Kenarı (%100)**. |
| Dihedral Açısı | ° | Kök profilinden uç profiline dihedral. |
| Burulma / Washout | ° | Uçtaki oturma açısı eksi kökteki oturma açısı. Negatif değer washout'tur. |
| Burulma Referansı | — | Profillerin çevresinde burulduğu veter noktası: **Hücum Kenarı (%0)**, **Çeyrek Veter (%25 c)**, **Yarım Veter (%50)**, **Menteşe Çizgisi (%75)** veya **Firar Kenarı (%100)**. |

<figure>
--8<-- "docs/modeling/images/angles.tr.svg"
</figure>

**Ok Açısı** veya **Dihedral Açısı** alanına yazılan değer her bölümün eğimini aynı
miktarda değiştirir; böylece kırıklar korunur. **Burulma / Washout** alanına yazılan
değer, farkı bölümlere açıklıkları oranında ekler. Formül, planform belirleyenlerinde
olduğu gibi saklanır ve değeri her değiştiğinde uygulanır.

**Ok Açısı Referansı**, her bölümün **Ok Açısı** değerinin ölçüldüğü çizgiyi de
belirler. Değiştirilince bölümlerin ok açısı değerleri aynı kalır, bu yüzden yüzeyin
şekli değişir.

## Uç kapağı ve kök uzantısı {#tip-cap-and-root-extension}

Proje Gezgini'nde bir taşıyıcı yüzeye sağ tıklayın ve **Ekle → Uç Kapağı** ya da (bir
gövdeye, booma veya poda bağlıysa) **Ekle → Kök Uzantısı** deyin. Bunlar ağaçta
taşıyıcı yüzeyin altında görünür ve kendi düzenleyicileri açılır. Uç kapağı olmayan
yüzey, uç profilinde düz biter; bir yüzeyin bir uç kapağı ve bir kök uzantısı olabilir.

Uç kapağının **Genel** bölümünde **Ad**, **Tür**, kapattığı **Taşıyıcı Yüzey** ve
**Şekil** vardır. Altındaki bölümler o şeklin parametrelerini gösterir.

| Şekil | Açıklama |
|---|---|
| Yuvarlak | Uç profilinin ötesinde yuvarlak bir kapak. Varsayılan. |
| Sivri | Uç profilinin ötesinde pahlı bir kapak. |
| Geriye Yatık | Hücum kenarı eğri, firar kenarı düz, incelen bir kapak. |
| Winglet | Uçtan yukarı kıvrılan bir winglet. |

Yuvarlak ve sivri kapaklar (**Kapak** bölümü):

| Parametre | Birim | Açıklama |
|---|---|---|
| Uzunluk | mm | Kapağın uç profilinin ne kadar ötesine uzandığı. Varsayılan 20. |
| Ok Kaydırması | mm | Kapağın dış ucunun X boyunca kayması. Varsayılan 0. |

Geriye yatık kapaklar (**Kapak** bölümü):

| Parametre | Birim | Açıklama |
|---|---|---|
| Uzunluk | mm | Kapağın uç profilinin ne kadar ötesine uzandığı. Varsayılan 30. |
| Veter Oranı | — | Dıştaki düz uç veterinin, uzatılmış uç genişliğine oranı (0.0–1.0). Varsayılan 0.15. |
| Hücum Kenarı Eğriliği | — | Hücum kenarının dolgunluğu: 0 düz pah, 0.75 çeyrek elips, 1 daha dolgun bir eğridir. Varsayılan 0.75. |

Yuvarlak ile Sivri arasında geçişte kapak değerleri korunur; diğer geçişlerde yeni
şeklin varsayılanlarından başlanır.

Winglet'ler (**Geometri**, **Hücum Kenarı**, **Firar Kenarı**, **Yönelim** ve
**Ölçekleme** bölümleri):

| Parametre | Birim | Açıklama |
|---|---|---|
| Teğet Geçiş | — | **Kesintisiz**, winglet kökünde kanadın hücum ve firar kenarı ok açılarını sürdürür ve kökteki iki ok açısını gizler. **Elle**, onları kullanır. |
| Yay Açıklığı | mm | Winglet'in eğrisi boyunca uzunluğu. Varsayılan 130. Altındaki satırlar ortaya çıkan **İzdüşüm Yüksekliği** (Z boyunca) ve **İzdüşüm Açıklığı** (Y boyunca) değerlerini gösterir. |
| Kökte Cant Açısı | ° | Winglet'i kökünün yakınında bu açıya doğru büker. Winglet kanattan her zaman açıklık boyunca ayrılır. 0 iken cant, Uçta Cant Açısı değerine eşit artarak ulaşır. Varsayılan 0. |
| Uçta Cant Açısı | ° | Winglet ucundaki cant açısı. Varsayılan 80. |
| Geçiş Yarıçapı | mm | Cant açısının, Kökte Cant Açısı'ndan Uçta Cant Açısı'na geçtiği, winglet boyunca uzunluk; ötesinde Uçta Cant Açısı'nda kalır. 0 iken cant bütün winglet boyunca eşit değişir. Varsayılan 0. |
| Hücum Kenarı: Kökte Ok Açısı, Uçta Ok Açısı | ° | Winglet'in kökündeki ve ucundaki hücum kenarı ok açısı. Varsayılanlar 20 ve 48. |
| Hücum Kenarı: Eğrilik | mm | Winglet'in ortasında hücum kenarının ek X kayması; iki uçta 0'a iner. Varsayılan 0. |
| Firar Kenarı: Kökte Ok Açısı, Uçta Ok Açısı | ° | Winglet'in kökündeki ve ucundaki firar kenarı ok açısı. Varsayılanlar 14 ve 24. |
| Firar Kenarı: Eğrilik | mm | Winglet'in ortasında firar kenarının ek X kayması; iki uçta 0'a iner. Varsayılan 0. |
| Kökte Toe Açısı, Uçta Toe Açısı | ° | Winglet ucundaki toe açısı ve Kökte Cant Açısı'nda olduğu gibi, köke yakın kesitlerin yöneldiği açı. Varsayılanlar 0 ve −1.5. |
| Kök Veteri Ölçeği | × | Winglet kök veterinin, kanadın uç veterine oranı. Varsayılan 1.0. |
| Uç Veteri Ölçeği | × | Winglet uç veterinin, kanadın uç veterine oranı. Varsayılan 0.45. |
| Uç Kalınlığı Ölçeği | × | Winglet ucundaki profil kalınlığının, kanadın uç profilininkine oranı. Varsayılan 0.7. |

Kanatta **End Caps** ayarıyla veya bir **Winglet** bileşeniyle kaydedilmiş projeler,
onların yerinde bir uç kapağıyla açılır; yeni düzenin kalması için projeyi kaydedin.

**Kök Uzantısı**, taşıyıcı yüzeyin içteki kökünü kapandığı yere bağlar. XZ'ye göre
simetriği olan yüzey, simetrik yarısıyla birleştiği o düzlemde kapanır. Diğer yüzeyler,
örneğin tek bir dikey stabilize, bağlı olduğu gövdenin, boomun veya podun içinde
kapanır: uzantı, kapanış kesitinin tamamı gövdenin içine girene kadar yüzeyin açıklığı
boyunca içeri ilerler; böylece eğimli veya eğri bir gövdeyle boşluk kalmadan birleşir.
Hiçbir gövdeye bağlı olmayan böyle bir yüzeyin uzantısı oluşmaz. **Genel** bölümünde
**Ad**, **Tür**, **Taşıyıcı Yüzey** ve **Şekil** vardır:

| Şekil | Açıklama |
|---|---|
| Düz | Kök profilini kapandığı yere kadar içeri doğru düz uzatır. |
| Kesintisiz | İçteki bölümün ok açısını, dihedralini, sivrilmesini ve burulmasını kapandığı yere kadar sürdürür. |
| Yumuşak Geçiş | Hücum kenarını, firar kenarını ve kalınlığı gövdeye doğru genişleten, kökünde kanada teğet bir geçiş. Varsayılan. |

Düz (**Kök Uzantısı** bölümü):

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| Yön | — | Yatay | XZ'ye göre simetriği olan yüzey için: **Yatay**, XY düzleminde düz uzatır; **Dihedrali İzle**, içteki bölümün dihedral düzlemi boyunca uzatır. Diğer yüzeyler kendi açıklıkları boyunca uzatılır. |

Kesintisiz'in başka parametresi yoktur.

Yumuşak Geçiş (**Kök Uzantısı**, **Hücum Kenarı**, **Firar Kenarı** ve **Kök Profili** bölümleri):

| Bölüm | Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|---|
| **Kök Uzantısı** | Açıklık | mm | 50 | Uzantının kapandığı yerden başlayan, geçişin gövdeye doğru genişlediği içteki açıklık; 0, tamamı boyunca genişletir. Aralık 0 ile 2000. |
| **Hücum Kenarı** | Uzama | × | 0.30 | Hücum kenarının gövdede ne kadar öne geldiği, kök veterine oranla. Aralık 0 ile 3. |
| **Hücum Kenarı** | Ayrılma Açısı | ° | 80 | Hücum kenarı eğrisinin gövdeden ayrıldığı açı. Aralık 0 ile 90. |
| **Hücum Kenarı** | Dolgunluk | — | 0.72 | Eğrinin dolgunluğu: 0 düz, 1 en dolgun. |
| **Hücum Kenarı** | Z Kaydırması | mm | 0 | Hücum kenarının gövdedeki dikey kayması. Aralık −1000 ile 1000. |
| **Firar Kenarı** | Uzama | × | 0.16 | Firar kenarının gövdede ne kadar geriye gittiği, kök veterine oranla. Aralık 0 ile 3. |
| **Firar Kenarı** | Ayrılma Açısı | ° | 82 | Firar kenarı eğrisinin gövdeden ayrıldığı açı. Aralık 0 ile 90. |
| **Firar Kenarı** | Dolgunluk | — | 0.70 | Eğrinin dolgunluğu. |
| **Firar Kenarı** | Z Kaydırması | mm | 0 | Firar kenarının gövdedeki dikey kayması. Aralık −1000 ile 1000. |
| **Kök Profili** | Kalınlık Ölçeği | × | 1.00 | Gövdedeki profil kalınlığının çarpanı. Aralık 0.1 ile 4.0. |

## Profil biçimlendirme {#airfoil-shaping}

| Parametre | Birim | Açıklama |
|---|---|---|
| Kesit Hizası | — | **Planforma Paralel**, bütün kanat profillerini XZ düzlemine paralel tutar. **Dihedrale Dik**, her profili yüzeye dik duracak şekilde döndürür: kökte ve uçta bölümün dihedrali kadar, iki bölümün birleştiği yerde iki dihedralin ortalaması kadar. |
| Firar Kenarı Kalınlığı | veter oranı | Bütün kanat profillerinin firar kenarına eklenen kalınlık. |
| Kalınlık Ölçeği | × | Bütün kanat profillerinin kalınlık çarpanı. |
| Kamburluk Ölçeği | × | Bütün kanat profillerinin kamburluk çarpanı. |

Son üçünü [Kanat Profilleri](airfoils.md#airfoil-shaping) sayfası anlatır.

## Varsayılan şekil {#default-shape}

Araç çubuğunun **Model** grubu her parçayı bir başlangıç şekliyle oluşturur. Yeni parça
oluşturulunca seçilir. Adı zaten kullanılıyorsa sonuna bir numara eklenir; örneğin
**Fuselage 2**.

| Özellik | Değer |
|---|---|
| Ad | Lifting Surface |
| Bağlı Olduğu Parça | Projedeki ilk gövde, yoksa Araç |
| Konum | 0, 0, 0: kök hücum kenarı, bağlı olduğu eksen takımının başlangıç noktasındadır |
| Kütle | 250 g |
| Simetri | Simetri XZ ya da bağlı olduğu bileşenin simetriği varsa onun düzlemi |
| Bölümler | Bir bölüm: açıklık 500 mm, dihedral 0°, burulma 0° |
| Veterler | Kök 220 mm, uç 110 mm |
| Kanat Profili | Kökte ve uçta NACA 2412 |
| Ok Açısı | Çeyrek veter çizgisinde −3.15°; hücum kenarı düz olur |
| Ok Açısı Referansı, Burulma Referansı | Çeyrek veter |
| Kesit Hizası | Planforma Paralel |
| Uç Kapağı | Yok (düz uç profili) |
| Planformu Belirleyenler | Açıklık, Kök Veteri, Uç Veteri |

Ortaya çıkan planformun açıklığı 1000 mm, alanı 16.5 dm², açıklık oranı 6.06 ve MAC
değeri 171.1 mm'dir. Yüzeyi gövde boyunca geriye taşımak için Yerleşim sekmesindeki
Konum X değerini değiştirin.
