# Aerodinamik

Aerodinamik eklentisi bütün uçağın kuvvetlerini, momentlerini ve kararlılık
türevlerini [AeroSandbox](https://github.com/peterdsharpe/AeroSandbox) ile
hesaplar. Dört analizi, [Alfa Taraması](#alpha-sweep), [Beta
Taraması](#beta-sweep), [Kontrol Yüzeyi Açısı](#control-deflection) ve
[Aerodinamik Çalışma Noktası](#aerodynamic-operating-point), bir de tek bir kanat
profili için aracı, [Kanat Profili Analizi](#airfoil-analysis), vardır. Bir analizin
nasıl eklenip çalıştırıldığı için bkz. [Analizler](index.md).

Aşağıdaki tablolardaki birimler varsayılanlardır; bkz. **Düzen → Ayarlar →
Birimler**.

## Yöntem {#method}

### Çözüm yöntemleri {#solver-methods}

Her analizin bir **Çözüm Yöntemi** parametresi vardır:

| Seçenek | AeroSandbox modeli | Notlar |
|---|---|---|
| AeroBuildup (Hızlı) | `AeroBuildup` | Varsayılan. Kanat kesitleri NeuralFoil ile hesaplanır; gövdeler Jorgensen'in ince gövde yöntemini kullanır. Dalga sürüklemesi dahildir. İndüklenmiş ve profil sürüklemesini ayrı ayrı ve Oswald verimini verir. |
| Girdap Kafesi (VLM) | `VortexLatticeMethod` | Taşıyıcı yüzeylerde doğrusal, viskoz olmayan girdap kafesi. **Açıklık Boyunca Panel** ve **Veter Boyunca Panel** değerlerini kullanır. Gövdeler modellenmez. |
| Taşıyıcı Çizgi (LLT) | `LiftingLine` | 2B kesit verili taşıyıcı çizgi. **Açıklık Boyunca Panel** değerini kullanır. |

Panel aralıkları kosinüs dağılımlıdır. VLM ve Taşıyıcı Çizgi'de **Açıklık Boyunca
Panel**, yüzeyin açıklık boyunca parçalarına uzunluklarıyla orantılı dağıtılır;
böylece kısa parçalarda (kontrol yüzeyi geçişleri veya kök geçişleri gibi) gereğinden
fazla panel birikmez. AeroBuildup panel ayarlarını kullanmaz.

### Geometrinin dönüştürülmesi {#geometry-conversion}

Analiz, Studio'daki aracı tek bir AeroSandbox uçağına dönüştürür. Yalnızca taşıyıcı
yüzeyler, kontrol yüzeyleri, gövdeler, boomlar ve podlar dönüştürülür. İtki
üniteleri, bataryalar ve noktasal kütleler yalnızca ağırlık merkezi üzerinden etki
eder. Konumlar milimetreden metreye çevrilir ve bileşenlerin bağlantı
dönüşümleriyle yerleştirilir. Eksen takımları için bkz.
[Yerleşim ve Bağlama](../modeling/placement.md); bileşen parametreleri için Modelleme
sayfalarına bakın.

**Taşıyıcı yüzeyler.** En az iki kesiti olan her taşıyıcı yüzey bir AeroSandbox
kanadı olur. Her kesit hücum kenarını, veterini ve kanat profilini 3B modelin çizdiği
gibi korur. Burulması, açıklık boyunca bakınca görülen oturma açısıdır; bu yüzden dik
duran bir dikey kuyruğun yunuslaması burulma vermez, sapması verir. **Kök Uzantısı**
varsa iç istasyonları da dahil edilir; **Yumuşak Geçiş** türündeki uzantı, eşit
aralıklı birkaç istasyona indirgenir. **Winglet** uç kapağı dahildir, diğer uç
kapakları değildir.

XZ'ye göre simetriği alınan bir yüzey (bkz.
[Simetri](../modeling/placement.md#mirroring)) tek bir simetrik kanat olur.

AeroBuildup ve Taşıyıcı Çizgi'de her yüzey açısı, simetrik kısım
\((\delta_r + \delta_l)/2\) ve antisimetrik kısım \((\delta_r - \delta_l)/2\) olarak
verilir; ikisi birlikte tek bir simetrik kanadın iki yanına kendi açısını verir.
VLM'de açı kanat profillerine işlenir; bu yüzden kanat yalnızca iki yanın açısı aynıysa
simetrik kalır.

XY veya YZ'ye göre simetriği alınan bir yüzey iki ayrı kanat olur. Referans
değerlerde yine tek yüzey sayılırlar. AeroBuildup o zaman her yarıyı, açıklık oranı
yarısı kadar olan bir kanat gibi ele alır ve taşımasını düşük hesaplar; bu yüzden
sonuca yüzeyin adını veren bir **Not** eklenir. VLM ve Taşıyıcı Çizgi bundan
etkilenmez.

**Kanat profilleri.** Şekli değiştirilmemiş 4 haneli bir NACA profili için
AeroSandbox'ın kendi analitik NACA kesiti kullanılır. Diğer bütün profiller,
geometrinin oluşturulduğu koordinatları kullanır. **Firar Kenarı Kalınlığı**,
**Kalınlık Ölçeği** ve **Kamburluk Ölçeği** bu koordinatlara uygulanır. Bkz.
[Kanat Profilleri](../modeling/airfoils.md).

**Kontrol yüzeyleri.** Bir taşıyıcı yüzeye bağlı kontrol yüzeyleri onun bölümlerine
işlenir. Kanat, her kontrol yüzeyinin açıklık başlangıcında ve bitişinde bölünür. Her
bölüm, 3B modeldeki menteşe çizgisinin kendi ortasındaki yerini alır; bu yer, yerel
veterin 0.05–0.95 ile sınırlı bir oranıdır. Böylece aerodinamik model **Kontrol Yüzeyi
Veteri** ve **Menteşe Ok Açısı** değerlerini çizildiği gibi izler. Bkz.
[Kontrol Yüzeyi](../modeling/control-surface.md).

Bir kontrol yüzeyinde ayarlanan **Yüzey Açısı** her zaman hesaba katılır. Kontrol
Yüzeyi Açısı analizi taramasını bir kontrol yüzeyinin açısına ekler; [Uçuş
Performansı](flight-performance.md#elevator-angle) da irtifa dümeni açısını her irtifa
dümeninin, elevonun ve ruddervator'ın açısına ekler.

Simetrik yarının açısını **Simetri Türü** belirler (bkz. [Simetrik
taraf](../modeling/control-surface.md#mirrored-side)). **Otomatik** seçiliyken Uçuş
Performansı'nın irtifa dümeni açısı, bir elevonun iki yarısında da aynıdır.

AeroBuildup ve Taşıyıcı Çizgi'de yüzey açıları AeroSandbox'a kontrol yüzeyi olarak
verilir. VLM'de her açı, kesitlerin kanat profillerine uygulanır ve paneller kontrol
yüzeyinin başladığı ve bittiği yerde kesilir; böylece yanındaki kanat açı almaz.

**Gövdeler, boomlar ve podlar.** Her gövde segmenti, boom veya pod bir AeroSandbox
gövdesi olur (simetriği alınan bir boom veya pod için iki). Her kesit, kendi
genişliği, yüksekliği ve yönelimiyle süper elips bir enkesit olur. Kesitlerin
arasındaki ek enkesitler, yüzeyi ve kubbelerini izler.

| Kesit profili | Enkesit |
|---|---|
| Nokta | Alanı sıfır olan kapanış; en küçük boyutta, 0.1 mm'lik bir daire olarak modellenir. |
| Daire | Aynı çapta daire. |
| Elips | Aynı genişlik ve yükseklikte elips. |
| Süper Elips | Kesitin genişliği, yüksekliği ve üst ile alt üslerinin ortalamasıyla süper elips. |
| Dikdörtgen | Süper elips; köşe yarıçapı büyüdükçe şekil yuvarlaklaşır. |
| Yamuk | Kareye yakın süper elips; genişliği, üst ve alt genişliğin büyüğüdür. |
| Üçgen | Aynı genişlik ve yükseklik içinde sivri şekilli süper elips. |
| Çokgen | Köşelerin sınırlayan kutusu içinde sivri şekilli süper elips. |

### Referans değerler {#reference-values}

Bütün katsayılar, sürüklemenin bileşenleri, statik marj, Reynolds sayısı ve [Uçuş
Performansı](flight-performance.md), **ana kanadın** referans değerlerini kullanır.
Ana kanat, planform alanı en büyük olan taşıyıcı yüzeydir. Simetriği alınan bir
yüzeyin iki yarısı da, iki AeroSandbox kanadı olduklarında bile, sayılır. Winglet
sayılmaz; **Yumuşak Geçiş** türündeki kök uzantısı, kök veteri düz devam ediyormuş gibi
sayılır.

| Değer | Tanım |
|---|---|
| \(S\) | Ana kanadın AeroSandbox'ın ölçtüğü planform alanı: kesitleri arasındaki panellerin toplam alanı; simetriği alınan yüzeyde iki yarı birlikte. |
| \(b\) | Ana kanadın uçtan uca açıklığı; y–z düzleminde ölçülür ve kökün merkez düzleme uzaklığını içerir. |
| \(\bar c\) | Ana kanadın AeroSandbox'ın hesapladığı ortalama aerodinamik veteri. |

\[
C_L = \frac{L}{qS},\quad C_D = \frac{D}{qS},\quad C_Y = \frac{Y}{qS},\quad
C_l = \frac{l}{qSb},\quad C_m = \frac{m}{qS\bar c},\quad C_n = \frac{n}{qSb},\quad
q = \tfrac{1}{2}\rho V^2
\]

Taşıma, sürükleme ve yan kuvvet rüzgâr eksenlerindedir. Yuvarlanma, yunuslama ve sapma
momentleri gövde eksenlerinde, moment referans noktasına göredir.

İndüklenmiş, profil ve dalga sürüklemesi katsayıları aynı \(S\) değerini kullanır;
yani \(C_{D_i} + C_{D_p} + C_{D_w} = C_D\).

### Moment referans noktası {#moment-reference-point}

Momentler, kütle modelinden gelen uçak ağırlık merkezine göre alınır; bu, **Araç**
seçilince görünen CG'nin aynısıdır. Bkz.
[Kütle ve Denge](../modeling/mass-balance.md). Uçağın kütlesi yoksa referans noktası,
ana kanadın ilk kesitinin \(y = 0\) düzlemindeki çeyrek veter noktasıdır.

### Atmosfer {#atmosphere}

Yoğunluk, viskozite ve ses hızı, verilen **İrtifa** için AeroSandbox'ın `Atmosphere`
modelinden gelir. Varsayılan modeli, Uluslararası Standart Atmosfer'e uydurulmuş düzgün
bir eğridir. Sıcaklık farkı verilemez. 0 m'nin altındaki irtifalar 0 m olarak
hesaplanır.

### Varsayımlar ve sınırlar {#assumptions-and-limits}

- Gövde dönme hızları sıfır olan kararlı uçuş.
- Pervane izi, itki veya başka bir itki sistemi etkisi yoktur.
- Gövde enkesitleri süper elipstir; bu yüzden dikdörtgen, yamuk, üçgen ve çokgenler
  yaklaşıktır.
- VLM viskoz değildir ve gövdeleri yok sayar. AeroBuildup ve Taşıyıcı Çizgi viskoz
  etkileri 2B kesit verisinden alır.
- AeroBuildup hızlı, yarı ampirik bir yöntemdir. Perdövites yakınındaki ve sonrasındaki
  sonuçlarını tahmin sayın.
- AeroBuildup, kanadın kuyruktaki aşağı akımını (downwash) hesaba katmaz; bu yüzden
  \(C_m\) eğrisinin eğimi, onu hesaba katan statik marjla uyuşmaz. Bkz.
  [Kararlılık](#stability).
- Çözücünün başarısız olduğu bir çalışma noktası tablolara girmez. Bütün noktalar
  başarısız olursa analiz hatayla durur.

## Taramalar {#sweeps}

Tarama analizleri, en küçükten en büyüğe, ikisi de dahil, eşit aralıklı noktaları
hesaplar. Nokta sayısı şudur:

\[
n = \max\!\left(\operatorname{round}\!\left(\frac{\text{max} - \text{min}}{\text{step}}\right) + 1,\ 2\right)
\]

Bu yüzden gerçek aralık adımdan biraz farklı olabilir; aralıktan büyük bir adımda da iki
uç hesaplanır. En büyük değer en küçükten büyük olmalıdır.

## Alfa Taraması {#alpha-sweep}

Sabit hava hızı, irtifa ve yana kayışta, bir hücum açısı aralığında uçağın polarını
hesaplar. Varsayılan adı: **Alpha Sweep**.

### Parametreler {#parameters}

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| En Küçük Hücum Açısı | ° | −5.0 | İlk hücum açısı. −90 ile 90 arası. |
| En Büyük Hücum Açısı | ° | 15.0 | Son hücum açısı. −90 ile 90 arası. |
| Hücum Açısı Adımı | ° | 1.0 | Hücum açısı artışı. 0.1 ile 20 arası. |
| Hava Hızı | m/s | 25.0 | Sabit hava hızı. 1 ile 300 arası. |
| İrtifa | m | 0 | Uçuş irtifası. −500 ile 25000 arası. |
| Yana Kayış (β) | ° | 0.0 | Sabit yana kayış açısı. −45 ile 45 arası. |
| Çözüm Yöntemi | — | AeroBuildup (Hızlı) | AeroBuildup (Hızlı), Girdap Kafesi (VLM) veya Taşıyıcı Çizgi (LLT). |
| Açıklık Boyunca Panel | — | 12 | VLM ve LLT için açıklık boyunca panel sayısı. 4 ile 50 arası. |
| Veter Boyunca Panel | — | 8 | VLM için veter boyunca panel sayısı. 2 ile 30 arası. |

### Tablo: Polar {#table-polar}

| Çıktı | Birim | Açıklama |
|---|---|---|
| Hücum Açısı (α) | ° | Hücum açısı. |
| CL | — | Taşıma katsayısı. |
| CD | — | Sürükleme katsayısı. |
| Cm | — | Yunuslama momenti katsayısı. |
| L/D | — | \(C_L / C_D\). |
| CDi | — | İndüklenmiş sürükleme katsayısı. Yalnızca AeroBuildup; VLM ve LLT'de 0. |
| CDp | — | Profil sürüklemesi katsayısı. Yalnızca AeroBuildup; VLM ve LLT'de 0. |
| Taşıma | N | Taşıma kuvveti. |
| Sürükleme | N | Sürükleme kuvveti. |

### Grafikler {#plots}

| Grafik | X ekseni | Seriler |
|---|---|---|
| CL - α | Hücum Açısı α | CL |
| CD - α | Hücum Açısı α | Toplam CD, İndüklenmiş CDi, Profil CDp |
| CL - CD | Sürükleme Katsayısı CD | Polar (CL) |
| L/D - α | Hücum Açısı α | L/D |
| Cm - α | Hücum Açısı α | Cm |

### Sonuç Özeti {#results-summary}

| Çıktı | Birim | Açıklama |
|---|---|---|
| En Yüksek Taşıma (CL,max) | — | Taramadaki en büyük CL. |
| CL,max Hücum Açısı | ° | O noktanın hücum açısı. |
| En Düşük Sürükleme (CD,min) | — | Taramadaki en küçük CD. |
| En Yüksek Verim (L/D,max) | — | Taramadaki en büyük L/D. |
| (L/D)max Hücum Açısı | ° | O noktanın hücum açısı. |
| Oswald Verimi (e) | — | Yalnızca AeroBuildup. AeroSandbox'ın ana kanat için verdiği verimin taramadaki ortalaması (bkz. [Referans değerler](#reference-values)). |
| Nötr Nokta | m | Bkz. [Kararlılık](#stability). α = 0°'de hesaplanır. |
| Statik Marj | % | Bkz. [Kararlılık](#stability). α = 0°'de hesaplanır. |

CL,max taramadaki en büyük değerdir, tahmin edilen perdövites noktası değildir.
**En Büyük Hücum Açısı** değerinde çıkıyorsa aralığı genişletin.

## Beta Taraması {#beta-sweep}

Sabit hücum açısı, hava hızı ve irtifada, bir yana kayış açısı aralığında uçağın yanal
ve yönsel tepkisini hesaplar. Varsayılan adı: **Beta Sweep**.

### Parametreler {#parameters_1}

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| En Küçük Yana Kayış | ° | −15.0 | İlk yana kayış açısı. −90 ile 90 arası. |
| En Büyük Yana Kayış | ° | 15.0 | Son yana kayış açısı. −90 ile 90 arası. |
| Yana Kayış Adımı | ° | 1.0 | Yana kayış artışı. 0.1 ile 20 arası. |
| Hücum Açısı | ° | 2.0 | Sabit hücum açısı. −20 ile 30 arası. |
| Hava Hızı | m/s | 25.0 | Sabit hava hızı. 1 ile 300 arası. |
| İrtifa | m | 0 | Uçuş irtifası. −500 ile 25000 arası. |
| Çözüm Yöntemi | — | AeroBuildup (Hızlı) | AeroBuildup (Hızlı), Girdap Kafesi (VLM) veya Taşıyıcı Çizgi (LLT). |
| Açıklık Boyunca Panel | — | 12 | VLM ve LLT için açıklık boyunca panel sayısı. 4 ile 50 arası. |
| Veter Boyunca Panel | — | 8 | VLM için veter boyunca panel sayısı. 2 ile 30 arası. |

### Tablo: Yana Kayış {#table-sideslip}

| Çıktı | Birim | Açıklama |
|---|---|---|
| Yana Kayış (β) | ° | Yana kayış açısı. |
| CY | — | Yan kuvvet katsayısı. |
| Cl | — | Yuvarlanma momenti katsayısı. |
| Cn | — | Sapma momenti katsayısı. |
| Yan Kuvvet | N | Yan kuvvet. |

### Grafikler {#plots_1}

| Grafik | X ekseni | Seriler |
|---|---|---|
| CY - β | Yana Kayış Açısı β | CY |
| Cl - β | Yana Kayış Açısı β | Cl (Yuvarlanma) |
| Cn - β | Yana Kayış Açısı β | Cn (Sapma) |

### Sonuç Özeti {#results-summary_1}

| Çıktı | Birim | Açıklama |
|---|---|---|
| CY_beta (Yan Kuvvet Eğimi) | 1/° | \(C_{Y_\beta}\). Bkz. [Kararlılık](#stability). |
| Cl_beta (Dihedral Etkisi) | 1/° | \(C_{l_\beta}\). Negatifse kararlıdır. |
| Cn_beta (Yön Kararlılığı) | 1/° | \(C_{n_\beta}\). Pozitifse kararlıdır. |

Bu türevler **Hücum Açısı** değerinde ve β = 0°'de hesaplanır. Kararlılık hesabı
başarısız olursa özet bunların yerine **CY_beta (tahmini)**, **Cl_beta (tahmini)** ve
**Cn_beta (tahmini)** değerlerini gösterir. Bunlar taramanın ilk ve son noktası
arasındaki eğimlerdir; örneğin

\[
C_{n_\beta} \approx \frac{C_{n,\text{last}} - C_{n,\text{first}}}{\beta_\text{last} - \beta_\text{first}}
\]

## Kontrol Yüzeyi Açısı {#control-deflection}

Sabit hücum açısı, yana kayış, hava hızı ve irtifada, bir yüzey açısı aralığında uçağın
tek bir kontrol yüzeyine tepkisini hesaplar. Varsayılan adı: **Control Deflection**.

Taranan açı, seçilen kontrol yüzeyinin **Yüzey Açısı** değerine eklenir; simetrik
yarıyı **Simetri Türü** belirler (bkz. [Geometrinin
dönüştürülmesi](#geometry-conversion)). Yeni bir analiz, tasarımın ilk kontrol yüzeyiyle
başlar. Seçilen yüzey tasarımdan silinirse, başka biri seçilene kadar analiz durur.

### Parametreler {#parameters_2}

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| Kontrol Yüzeyi | — | İlk kontrol yüzeyi | Tasarımın kontrol yüzeylerinden biri, adıyla. |
| En Küçük Yüzey Açısı | ° | −20.0 | İlk yüzey açısı δ. −90 ile 90 arası. |
| En Büyük Yüzey Açısı | ° | 20.0 | Son yüzey açısı δ. −90 ile 90 arası. |
| Yüzey Açısı Adımı | ° | 2.0 | Yüzey açısı artışı. 0.5 ile 20 arası. |
| Hücum Açısı | ° | 2.0 | Sabit hücum açısı. −20 ile 30 arası. |
| Yana Kayış (β) | ° | 0.0 | Sabit yana kayış açısı. −45 ile 45 arası. |
| Hava Hızı | m/s | 25.0 | Sabit hava hızı. 1 ile 300 arası. |
| İrtifa | m | 0 | Uçuş irtifası. −500 ile 25000 arası. |
| Çözüm Yöntemi | — | AeroBuildup (Hızlı) | AeroBuildup (Hızlı) veya Girdap Kafesi (VLM). |

Kontrol Yüzeyi Açısı analizinin panel parametresi yoktur. VLM, açıklık boyunca 12, veter
boyunca 8 panelle çalışır.

### Tablo: Tepki {#table-response}

| Çıktı | Birim | Açıklama |
|---|---|---|
| Yüzey Açısı δ | ° | Kontrol yüzeyinin açısı. |
| CL | — | Taşıma katsayısı. |
| CD | — | Sürükleme katsayısı. |
| Cm | — | Yunuslama momenti katsayısı. |
| Cl | — | Yuvarlanma momenti katsayısı. |
| Cn | — | Sapma momenti katsayısı. |

### Grafikler {#plots_2}

| Grafik | X ekseni | Seriler |
|---|---|---|
| Cm - δ | Yüzey Açısı δ | Cm |
| CL - δ | Yüzey Açısı δ | CL |
| Cl, Cn - δ | Yüzey Açısı δ | Cl (Yuvarlanma), Cn (Sapma) |

### Sonuç Özeti {#results-summary_2}

| Çıktı | Birim | Açıklama |
|---|---|---|
| Kontrol Yüzeyi | — | Taranan kontrol yüzeyinin adı. |
| Cm_delta (Yunuslama Etkinliği) | 1/° | \(\partial C_m / \partial \delta\). |
| CL_delta (Taşıma Etkinliği) | 1/° | \(\partial C_L / \partial \delta\). |
| Cl_delta (Yuvarlanma Etkinliği) | 1/° | \(\partial C_l / \partial \delta\). |
| Cn_delta (Sapma Etkinliği) | 1/° | \(\partial C_n / \partial \delta\). |

Her türev, taramanın hesaplanan bütün noktalarından geçirilen bir doğrunun en küçük
kareler eğimidir:

\[
\frac{\partial C}{\partial \delta} =
\frac{\sum_i (\delta_i - \bar\delta)(C_i - \bar C)}{\sum_i (\delta_i - \bar\delta)^2}
\]

Doğrusal olmayan bir tepkide, örneğin büyük açılarda, eğim aralığa bağlıdır. Belirli bir
açının yakınındaki eğimi almak için aralığı daraltın.

## Aerodinamik Çalışma Noktası {#aerodynamic-operating-point}

Tek bir uçuş koşulundaki kuvvetleri ve katsayıları hesaplar. Varsayılan adı:
**Aerodynamic Operating Point**.

### Parametreler {#parameters_3}

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| Hücum Açısı | ° | 2.0 | Uçuştaki hücum açısı. −20 ile 30 arası. |
| Yana Kayış (β) | ° | 0.0 | Uçuştaki yana kayış açısı. −45 ile 45 arası. |
| Hava Hızı | m/s | 25.0 | Uçuştaki hava hızı. 1 ile 300 arası. |
| İrtifa | m | 0 | Uçuş irtifası. −500 ile 25000 arası. |
| Çözüm Yöntemi | — | AeroBuildup (Hızlı) | AeroBuildup (Hızlı), Girdap Kafesi (VLM) veya Taşıyıcı Çizgi (LLT). |
| Açıklık Boyunca Panel | — | 12 | VLM ve LLT için açıklık boyunca panel sayısı. 4 ile 50 arası. |
| Veter Boyunca Panel | — | 8 | VLM için veter boyunca panel sayısı. 2 ile 30 arası. |

### Tablo: Durum {#table-state}

| Çıktı | Birim | Açıklama |
|---|---|---|
| Hücum Açısı (α) | ° | Hücum açısı. |
| Yana Kayış (β) | ° | Yana kayış açısı. |
| Hava Hızı | m/s | Hava hızı. |
| CL | — | Taşıma katsayısı. |
| CD | — | Sürükleme katsayısı. |
| Cm | — | Yunuslama momenti katsayısı. |
| L/D | — | \(C_L / C_D\). |
| CY | — | Yan kuvvet katsayısı. |
| Cl | — | Yuvarlanma momenti katsayısı. |
| Cn | — | Sapma momenti katsayısı. |
| Taşıma | N | Taşıma kuvveti. |
| Sürükleme | N | Sürükleme kuvveti. |
| Yan Kuvvet | N | Yan kuvvet. |

Grafiği yoktur.

### Sonuç Özeti {#results-summary_3}

| Çıktı | Birim | Açıklama |
|---|---|---|
| Taşıma Katsayısı (CL) | — | Taşıma katsayısı. |
| Sürükleme Katsayısı (CD) | — | Sürükleme katsayısı. |
| Yunuslama Momenti (Cm) | — | Yunuslama momenti katsayısı. |
| L/D Oranı | — | \(C_L / C_D\). |
| Taşıma Kuvveti | N | Taşıma kuvveti. |
| Sürükleme Kuvveti | N | Sürükleme kuvveti. |
| Yan Kuvvet | N | Yan kuvvet. |
| Dinamik Basınç | Pa | \(q = \tfrac{1}{2}\rho V^2\). |
| Mach Sayısı | — | \(M = V / a\); \(a\) ses hızıdır. |
| Reynolds Sayısı | — | \(Re = \rho V \bar c / \mu\). |
| Nötr Nokta | m | Bkz. [Kararlılık](#stability). |
| Statik Marj | % | Bkz. [Kararlılık](#stability). |

## Kararlılık {#stability}

Alfa Taraması, Beta Taraması ve Aerodinamik Çalışma Noktası özetlerinde kararlılık
sonuçları vardır. Bunlar AeroSandbox'ın tek bir koşuldaki kararlılık türevi hesabından
gelir: çalışma noktasında **Hücum Açısı** ve **Yana Kayış (β)**, Alfa Taraması'nda
α = 0° ve **Yana Kayış (β)**, Beta Taraması'nda **Hücum Açısı** ve β = 0°.
AeroSandbox türevleri sonlu farklarla bulur. Bu hesap, analizin kendi **Açıklık Boyunca
Panel** ve **Veter Boyunca Panel** değerlerini ve panel dağılımını kullanır. Başarısız
olursa kararlılık satırları özette yer almaz.

İki yön farklı modeller kullanır:

- **Yunuslama**: nötr nokta ve statik marj, **Çözüm Yöntemi** ne olursa olsun aynı
  modelden gelir. Taşıyıcı yüzeyler, kanadın kuyruktaki aşağı akımını içeren girdap
  kafesiyle hesaplanır; gövdelerin, boomların ve podların taşıması ve momenti
  AeroBuildup'tan gelir. Tek başına AeroBuildup aşağı akımı hesaba katmaz ve statik
  marjı olduğundan büyük gösterir.
- **Yana kayış**: yana kayış türevleri seçilen **Çözüm Yöntemi** ile hesaplanır.

AeroSandbox açı türevlerini radyan başına verir. Studio bunları derece başına gösterir:

\[
C_{Y_\beta}\,[1/°] = \frac{\pi}{180}\,\frac{\partial C_Y}{\partial \beta}\,[1/\text{rad}],
\quad C_{l_\beta}\text{ ve }C_{n_\beta}\text{ için de aynı}
\]

**Nötr nokta.** Nötr noktanın araç eksenlerinde, metre cinsinden x konumu; moment
referans noktası \(x_\text{ref}\) çevresindeki yunuslama ve taşıma eğimlerinden bulunur:

\[
x_{np} = x_\text{ref} - \frac{C_{m_\alpha}}{C_{L_\alpha}}\,\bar c
\]

Burada \(\bar c\) referans veterdir.

**Statik marj.** CG'den nötr noktaya uzaklık, aynı referans veter \(\bar c\) değerinin
yüzdesi olarak:

\[
SM = \frac{x_{np} - x_{cg}}{\bar c} \times 100
\]

\(x_{cg}\), moment referans noktasının x konumudur. Pozitif statik marj, nötr noktanın
CG'nin arkasında olduğu anlamına gelir; uçak yunuslamada statik olarak kararlıdır.

!!! warning "Önce kütleleri tanımlayın"
    Uçağın kütlesi yoksa \(x_{cg}\) aerodinamik referans noktasıdır (bkz. [Moment
    referans noktası](#moment-reference-point)) ve statik marj gerçek uçak hakkında bir
    şey söylemez. Statik marjı okumadan önce bileşenlerin kütlelerini girin.

## Kanat Profili Analizi {#airfoil-analysis}

**Araçlar → Aerodinamik → Kanat Profili Analizi…**, tek bir kanat profilinin 2B polarını
hesaplayan bir pencere açar. Projeyi değiştirmez. Analiz, AeroSandbox ile birlikte
kurulan ve kanat profili aerodinamiğinin yapay sinir ağı modeli olan NeuralFoil'i
kullanır.

1. **Profil** alanında listeden bir kanat profili seçin, 4 veya 5 haneli bir NACA kodu
   yazın, [kanat profili veritabanında](../modeling/airfoils.md#airfoil-database)
   aramak için **Seç…** düğmesine ya da bir koordinat dosyası (`.dat`, `.txt`, `.cor`
   veya `.af`) yüklemek için **.dat Al** düğmesine tıklayın.
2. **Model** seçin ve **Analiz Aralığı** değerlerini ayarlayın.
3. **Analizi Çalıştır** düğmesine tıklayın. Analiz çalışırken pencere kapatılamaz.

### Girdiler {#inputs}

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| Profil | — | NACA 2412 | Kanat profili. Bkz. [Kanat Profilleri](../modeling/airfoils.md). |
| Model | — | large | NeuralFoil modelinin büyüklüğü: small, medium, large veya xlarge. |
| en küçük α | ° | −8 | İlk hücum açısı. −30 ile 30 arası. |
| en büyük α | ° | 18 | Son hücum açısı. En küçük α'dan büyük olmalıdır. −30 ile 30 arası. |
| Nokta Sayısı | — | 27 | İki uç dahil, eşit aralıklı açıların sayısı. 3 ile 181 arası. |
| Reynolds | — | 500000 | Vetere göre Reynolds sayısı. 1000 ile 100000000 arası. |
| Mach | — | 0.05 | Serbest akış Mach sayısı. 0 ile 0.95 arası. |
| Ncrit | — | 9 | Sınır tabakası geçişinin büyütme katsayısı \(N_\text{crit}\). 1 ile 14 arası. |

### Çıktılar {#outputs}

**Eğriler** sekmesi dört grafik gösterir:

| Grafik | X ekseni | Y ekseni |
|---|---|---|
| Taşıma Eğrisi | α (°) | CL |
| Sürükleme Poları | CD | CL |
| Yunuslama Momenti | α (°) | CM |
| Aerodinamik Verim | α (°) | L/D |

**Veri** sekmesi her noktayı listeler:

| Çıktı | Birim | Açıklama |
|---|---|---|
| α (°) | ° | Hücum açısı. |
| CL | — | Kesit taşıma katsayısı. |
| CD | — | Kesit sürükleme katsayısı. |
| CM | — | Çeyrek vetere göre kesit yunuslama momenti katsayısı. |
| L/D | — | \(C_L / C_D\). |
| Üst Xtr | — | Üst yüzeyde geçişin yeri, veterin oranı olarak. |
| Alt Xtr | — | Alt yüzeyde geçişin yeri, veterin oranı olarak. |

Durum satırı kanat profilini, modeli ve nokta sayısını gösterir. Sonuçlar oturum boyunca
bellekte tutulur. Aynı kanat profili ve girdiler yeniden çalıştırılınca bunlar
kullanılır; durum satırı o zaman "önbellekten" ile biter.
