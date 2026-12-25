# Kanat Profilleri

Bir taşıyıcı yüzeyin her profil istasyonunda bir kanat profili vardır: Studio'nun
koordinatlarını ürettiği 4 veya 5 haneli bir NACA kodu ya da kanat profili
veritabanından veya bir `.dat` dosyasından gelen, adı olan bir koordinat kümesi.

## Kanat profili seçme {#choosing-an-airfoil}

1. Bir taşıyıcı yüzey seçin ve **Parametreler** sekmesini açın.
2. **Bölümler** tablosunda bir bölüm seçin.
3. Tablonun altındaki **Kök Kanat Profili** veya **Uç Kanat Profili** satırında
   şunlardan birini yapın:
    - Bir NACA kodu veya veritabanındaki bir profilin adını yazıp Enter'a basın.
      Studio siz yazarken ad önerir.
    - Her profilin şeklini, kalınlığını ve kamburluğunu gösteren listede
      veritabanını aramak için **Seç** düğmesine tıklayın.
    - Bir [koordinat dosyası](#importing-a-coordinate-file) yüklemek için klasör
      düğmesine tıklayın.

Bir NACA kodu `2412`, `NACA 2412` veya `naca2412` diye yazılabilir. Adlarda büyük
küçük harf, boşluk ve tire fark etmez: `SD-7037`, `sd7037` profilini bulur.
Üretecin oluşturamadığı bir kod (bkz. [Kabul edilen kodlar](#accepted-codes)) veya
bilinmeyen bir ad reddedilir: hücre hatalı olarak işaretlenir, nedenini ipucu ve
durum çubuğu söyler, proje değişmez.

Bir bölümün kökü, önceki bölümün ucudur; bu yüzden 1. bölümün uç profilini
değiştirmek 2. bölümün kök profilini de değiştirir. Bir hücreye tıklayınca
istasyonu 3B Görüntüleyici'de vurgulanır.

### Projede saklananlar {#what-the-project-stores}

Bir NACA profili koduyla saklanır. Diğer profiller adlarıyla ve birim vetere
ölçeklenmiş koordinat noktalarıyla saklanır; böylece proje veritabanına veya `.dat`
dosyasına bağlı kalmaz.

## Kanat profili veritabanı {#airfoil-database}

Veritabanında UIUC veritabanının AeroSandbox ile gelen yaklaşık 2,150 profili ve
Studio'nun 18 profili vardır. Bu 18 profilin dokuzu koordinat dosyalarından gelir:

| Ad | Kalınlık / kamburluk | Tipik kullanım |
|---|---|---|
| Clark-Y | %11.7 / %3.4 | Altı düz, genel amaçlı profil. |
| Selig S1223 | %12.1 / %8.7 | Düşük Reynolds sayıları için yüksek taşımalı profil. |
| Selig S8036 | %16.0 / %1.9 | Düşük Reynolds sayıları için kalın profil. |
| Selig S9027 | %8.0 / %0 | Düşük Reynolds sayıları için ince, simetrik profil. |
| Eppler E423 | %12.5 / %10.0 | Düşük Reynolds sayıları için yüksek taşımalı profil. |
| Wortmann FX 63-137 | %13.7 / %6.0 | Yavaş, düşük Reynolds sayılı uçuş için yüksek taşımalı profil. |
| Drela AG24 | %8.4 / %2.2 | Mark Drela'nın model planörler için tasarladığı ince profil. |
| MH 45 | %9.8 / %1.7 | Kuyruksuz uçaklar için refleksli profil. |
| MH 60 | %10.1 / %1.8 | Kuyruksuz uçaklar için refleksli profil. |

Diğer dokuzu, kod olarak saklanan 0006, 0009, 0012, 0015, 2412, 2414, 4412, 4415 ve
23012 NACA profilleridir.

## NACA üreteci {#naca-generator}

### Kabul edilen kodlar {#accepted-codes}

| Seri | Haneler | Kurallar |
|---|---|---|
| 4 haneli | `MPTT` | Tam dört hane. Kambur bir profilde (M > 0) kamburluk konumu P 1 ile 9 arasında olmalıdır. M = 0 ise profil simetriktir ve P kullanılmaz. |
| 5 haneli | `LPQTT` | Tam beş hane. Q = 0 standart kamburluk hattını verir ve P 1 ile 5 arasında olmalıdır. Q = 1 refleksli kamburluk hattını verir ve P 2 ile 5 arasında olmalıdır. Diğer Q değerleri reddedilir. |

Örneğin `2012`, kamburluğu %2 ama kamburluk konumu 0 olduğu için; `23212` ise refleks
hanesi 2 olduğu için reddedilir.

### Noktalar {#points}

Üreteç, veter boyunca kosinüs aralıklı 65 istasyon yerleştirir; böylece noktalar
hücum ve firar kenarlarında daha sık olur:

\[
x_i = \tfrac{1}{2}\left(1 - \cos\frac{\pi i}{64}\right), \qquad i = 0, 1, \dots, 64
\]

Üst yüzey 65 istasyonun hepsini, alt yüzey hücum kenarından sonraki 64 istasyonu
kullanır; böylece bir NACA profilinin 129 noktası olur. Diğer bütün profillerdeki
gibi döngü üst firar kenarında başlar, hücum kenarından geçer ve alt firar kenarında
biter. Koordinatlar veterin kesirleridir; hücum kenarı \(x = 0\), firar kenarı
\(x = 1\) noktasındadır.

### Kalınlık {#thickness}

İki seri de standart NACA kalınlık dağılımını kullanır; burada \(t\), son iki hanenin
100'e bölümüdür:

\[
y_t = 5t\left(0.2969\sqrt{x} - 0.1260\,x - 0.3516\,x^2 + 0.2843\,x^3 - 0.1015\,x^4\right)
\]

Firar kenarı kapalı değildir. \(x = 1\) noktasında yarı kalınlık \(0.0105\,t\)
olduğundan firar kenarının kalınlığı \(0.021\,t\) olur; %12'lik bir profilde bu,
veterin yaklaşık %0.25'idir. Bütün bir yüzeyin firar kenarını değiştirmek için
[Profil Biçimlendirme](#airfoil-shaping) altındaki **Firar Kenarı Kalınlığı** değerini
kullanın.

### 4 haneli kamburluk hattı {#4-digit-mean-line}

\(m\) ilk hanenin 100'e, \(p\) ikinci hanenin 10'a bölümü olmak üzere:

\[
y_c =
\begin{cases}
\dfrac{m}{p^2}\left(2px - x^2\right), & x < p \\[2ex]
\dfrac{m}{(1-p)^2}\left(1 - 2p + 2px - x^2\right), & x \ge p
\end{cases}
\qquad
\frac{dy_c}{dx} =
\begin{cases}
\dfrac{2m}{p^2}\left(p - x\right), & x < p \\[2ex]
\dfrac{2m}{(1-p)^2}\left(p - x\right), & x \ge p
\end{cases}
\]

`2412` için bu, veterin %40'ında %2 kamburluk ve %12 kalınlık verir. \(m = 0\) ise
kamburluk hattı veter hattıdır.

### 5 haneli kamburluk hattı {#5-digit-mean-line}

İlk hane \(L\), tasarım taşıma katsayısını belirler: \(C_{l,d} = 0.15\,L\). İkinci hane
\(P\) tablodaki kamburluk hattını seçer; en büyük kamburluk veterin yaklaşık %\(5P\)
noktasındadır. Üçüncü hane standart (0) veya refleksli (1) kamburluk hattını
seçer. Tablodaki sabitler \(C_{l,d} = 0.3\) içindir; Studio \(k_1\) değerini
\(C_{l,d} / 0.3\) ile ölçekler.

| P | Standart \(r\) | Standart \(k_1\) | Refleksli \(r\) | Refleksli \(k_1\) | Refleksli \(k_2/k_1\) |
|---|---|---|---|---|---|
| 1 | 0.0580 | 361.4 | — | — | — |
| 2 | 0.1260 | 51.64 | 0.1300 | 51.99 | 0.000764 |
| 3 | 0.2025 | 15.957 | 0.2170 | 15.793 | 0.00677 |
| 4 | 0.2900 | 6.643 | 0.3180 | 6.520 | 0.0303 |
| 5 | 0.3910 | 3.230 | 0.4410 | 3.191 | 0.1355 |

Standart kamburluk hattı:

\[
y_c =
\begin{cases}
\dfrac{k_1}{6}\left(x^3 - 3rx^2 + r^2(3 - r)\,x\right), & x < r \\[2ex]
\dfrac{k_1 r^3}{6}\left(1 - x\right), & x \ge r
\end{cases}
\]

Refleksli kamburluk hattı:

\[
y_c =
\begin{cases}
\dfrac{k_1}{6}\left[(x - r)^3 - \dfrac{k_2}{k_1}(1 - r)^3 x - r^3 x + r^3\right], & x < r \\[2ex]
\dfrac{k_1}{6}\left[\dfrac{k_2}{k_1}(x - r)^3 - \dfrac{k_2}{k_1}(1 - r)^3 x - r^3 x + r^3\right], & x \ge r
\end{cases}
\]

`23012` için bu, veterin %15'inde %1.84 en büyük kamburluk verir.

### Üst ve alt yüzey {#upper-and-lower-surface}

İki seride de kalınlık, \(\theta = \arctan(dy_c/dx)\) olmak üzere kamburluk hattına dik
uygulanır:

\[
x_u = x - y_t \sin\theta, \quad z_u = y_c + y_t \cos\theta, \qquad
x_l = x + y_t \sin\theta, \quad z_l = y_c - y_t \cos\theta
\]

## Koordinat dosyası alma {#importing-a-coordinate-file}

Bir bölümün **Kök Kanat Profili** veya **Uç Kanat Profili** satırındaki klasör
düğmesine tıklayıp bir `.dat`, `.txt`, `.cor` veya `.af` dosyası seçin. Profil
veritabanına değil, projeye kaydedilir: başka bir istasyon için dosyayı yeniden
yükleyin.

### Kabul edilen biçimler {#accepted-formats}

Yaygın iki koordinat biçimi de okunur:

- **Selig**: ilk satır addır. Noktalar tek bir döngü halinde, firar kenarından üst
  yüzey boyunca hücum kenarına ve alt yüzey boyunca yeniden firar kenarına gider.
- **Lednicer**: ilk satır addır. İkinci satırda üst ve alt yüzey noktalarının sayısı
  vardır, örneğin `61. 61.`. Ardından hücum kenarından firar kenarına üst yüzey, sonra
  yine hücum kenarından firar kenarına alt yüzey gelir.

Bir dosya, ikinci satırında tam iki sayı varsa, bunların en az biri 5'ten büyükse ve en
az biri tam sayıysa Lednicer olarak okunur. Değerler boşluk, sekme veya virgülle
ayrılabilir. Ek açıklama satırları gibi sayı çifti olmayan satırlar atlanır.

İlk satır profilin adı olur. Koordinatlar, veter \(x = 0\) ile \(x = 1\) arasında olacak
ve hücum kenarı, yani \(x\) değeri en küçük nokta, \(x = 0\) noktasına gelecek şekilde
kaydırılıp ölçeklenir. Koordinatlar döndürülmez.

Dosya boşsa, 3'ten az koordinat noktası varsa ya da üst veya alt yüzey noktası yoksa
işlem bir **Kanat Profili Alma** iletisiyle durur.

## Profil Biçimlendirme {#airfoil-shaping}

Taşıyıcı yüzey düzenleyicisinin **Profil Biçimlendirme** kısmı, o yüzeyin bütün
profillerini hem 3B modelde hem aerodinamik modelde birden değiştirir. Saklanan
profiller değişmez.

| Parametre | Birim | Açıklama |
|---|---|---|
| Firar Kenarı Kalınlığı | veterin kesri | Firar kenarına eklenen kalınlık, 0 ile 0.05 arasında. Eklenen kalınlık hücum kenarındaki 0'dan başlayıp doğrusal olarak artar. |
| Kalınlık Ölçeği | × | Profil kalınlığının çarpanı, 0.1 ile 3.0 arasında. |
| Kamburluk Ölçeği | × | Kamburluk hattının çarpanı, 0 ile 3.0 arasında. 0, profilleri simetrik yapar. |

Aynı kısımdaki **Kesit Hizası**, [Taşıyıcı Yüzey](lifting-surface.md#airfoil-shaping)
sayfasında anlatılır.

## Kanat Profili Analizi aracı {#airfoil-analysis-tool}

**Araçlar → Aerodinamik → Kanat Profili Analizi…**, tek bir profili projeyi değiştirmeden
NeuralFoil ile analiz eder. Bkz.
[Aerodinamik](../analyses/aerodynamics.md#airfoil-analysis).
