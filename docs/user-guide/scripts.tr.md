# Betikler

Bir Python betiği, Studio'da veya penceresi olmadan, projeleri değiştirir, analiz eder ve
bulduklarını kaydeder. Studio'nun kurulu olduğu Python'da, Studio'daki eklentilerle
çalışır.

```python
from setuav_studio import Angle, Formula, Length, Project, run_all
from setuav_studio.analyses import LevelFlight

talon = Project.open("talon.suav")
talon.half_span = Length.mm(700)
talon.main_wing.span = Formula(2 * talon.half_span)
talon.cruise = LevelFlight(alpha_step=Angle.deg(2))

variants = []
for half_span in (600, 675, 750, 825):
    variant = talon.copy()
    variant.half_span = half_span
    variants.append(variant)

results = run_all([variant.cruise for variant in variants])

for variant, result in zip(variants, results):
    print(variant.main_wing.span, variant.mass, result.stall_speed, result.ld_max)

variants[-1].save("talon-1650.suav")
```

## Studio'da betikler {#scripts-in-studio}

Proje Gezgini'ndeki **Betikler**, projenin betiklerini listeler; bunlar proje dosyasında
saklanır. Araç çubuğunda ve **Betikler**'e sağ tıklayınca **Yeni Betik**, seçili betik için
de **Betiği Çalıştır** ve **Betiği Farklı Kaydet…** vardır; sonuncusu betiğin kodunu
bilgisayarınızda bir dosyaya kaydeder. Bir betiğe sağ tıklayarak onu VS Code'da da
açabilir, yeniden adlandırabilir, çoğaltabilir veya silebilirsiniz. Silme geri alınamaz.

Bir betiği sekmede açmak için onu seçin:

[![Çalıştırıldıktan sonra sekmesinde bir betik, bölümleri numaralı](images/script.webp)](images/script.webp)

1. **Çalıştır** (F5), betiği açık projede çalıştırır; proje betikte `Project.active()`
   olur. **Durdur** betiği sonlandırır.
2. Betiğin kodu. Yazdıklarınız hemen projede saklanır; projeyi siz kaydedersiniz.
3. **Çıktı**, betiğin yazdırdıklarını gösterir; katlamak için başlığına tıklayın.
4. `save` ile sakladığı tablolar ve grafikler betiğin altında listelenir. Betik yeniden
   çalışınca yenileriyle değiştirilir; o zamandan beri tasarım değiştiyse Studio betiği
   işaretler.

Betik bitene kadar proje düzenlenemez; bitince bütün değişiklikleri tek adım olarak alır ve
**Geri Al** hepsini birden geri alır. Hata veren veya durdurulan bir betik hiçbir şeyi değiştirmez;
hata verdiği satır işaretlenir. Studio'da `save()` gerekmez: betik onu çağırırsa projeyi
Studio kaydeder.

Bir betik değer sormak için Python'ın kendi `input` fonksiyonunu kullanır:

```python
margin = float(input("Target margin (%): "))
step = Length.mm(float(input("Step (mm): ") or 15))  # 15 when nothing is typed
```

Sorusu **Çıktı**'da, altında yanıtın yazılacağı bir satırla görünür; Enter yanıtı betiğe
verir. Bu sırada proje düzenlenemez, **Durdur** betiği sonlandırır. Terminalde aynı betik
orada sorar.

Projeyle birlikte gelen bir betik burada ilk kez çalışmadan önce size sorulur: bir betik, bu
bilgisayarda sizin yapabildiğiniz her şeyi yapabilir.

Düzenleyici, noktadan sonra, siz yazarken veya Ctrl+Space ile bir adın devamını önerir: açık
projenin parçaları, alanları ve birimleri, seçenekler ve tablolarının sütunlarıyla birlikte
betiğin kendi ekledikleri. Enter veya Tab seçileni yazar.

**VS Code'da Aç**, betiği aynı ad önerileriyle orada açar. Studio ile VS Code aynı metni
kullanır: proje kapanana kadar VS Code'da kaydedilen hemen Studio'da, Studio'daki de VS
Code'dadır.

## Her proje için betikler {#scripts-for-every-project}

Her projede işe yarayan bir betiği Studio'ya kaydedersiniz; böylece kendi aracınız olur:
**Araçlar → Betikleri Yönet…** bunların tablosunu açar. **Yeni…**, başka bir yer
seçmezseniz Studio'nun veri klasöründeki `scripts` klasörüne bir betik yazar ve açar.
**Ekle…**, sizdeki bir Python dosyasını listeye alır, dosya yerinde kalır. **Düzenle**
betiği açar; **Kaldır** onu tablodan çıkarır, dosyasını bırakır. Açıklama, betiğin
docstring'inin ilk satırıdır:

```python
"""Where the battery goes for a static margin of 8 %."""
```

Böyle bir betik, ana pencerenin yanında kendi penceresinde açılır. Proje olmadan da
yazılır; yazdıklarınız dosyasında saklanır.

**Araçlar → Betik Çalıştır…**, birini açık projede çalıştırır. Penceresinde betiğin
yazdırdıkları, hata verirse kodu da görünür. Kaydettiği tablolar ve grafikler projede,
**Betikler** altında betiğin adıyla durur.

## Terminalden betik çalıştırma {#running-a-script-from-a-terminal}

```text
setuav-studio script spans.py talon.suav
```

komutu `spans.py` betiğini `talon.suav` üzerinde çalıştırır; proje betikte
`Project.active()` olur:

```python
from setuav_studio import Length, Project

talon = Project.active()
talon.main_wing.span = Length.m(1.4)
talon.save()
```

Dosya yalnızca betik onu kaydedince değişir. Projelerini kendisi açan bir betik proje
verilmeden çalıştırılır: `setuav-studio script spans.py`. Hata veren betik hangi satırda
hata verdiğini söyler ve komutun çıkış kodu 1 olur.

## Tasarım {#the-design}

Projedeki her şey için tek kural vardır: `talon.name = Type(...)` ekler, `talon.name` onun
kendisidir, `del talon.name` kaldırır.

| Betik | Anlamı |
|---|---|
| `talon.main_wing.span` | Bir alanı okur. |
| `talon.main_wing.span = Length.m(1.2)` | Alana, düzenleyicisinin yaptığı gibi değer verir. |
| `talon.main_wing.sections[0].tip_chord = Length.mm(160)` | Tablodaki bir değeri verir. Satırlar 0'dan sayılır, `sections[-1]` sonuncusudur. |
| `talon.main_wing.sections.append()` | Tabloya, düzenleyicisinin yaptığı gibi bir satır ekler ve onu verir. `del talon.main_wing.sections[-1]` bir satırı kaldırır. |
| `talon.battery.pack_mass = None` | Boş olabilen bir alanı boşaltır: değer yeniden diğerlerinden türetilir veya varsayılanı olur. |
| `talon.half_span = Length.mm(700)` | Bir sabit ekler veya değerini değiştirir. |
| `talon.taper = Number(0.6)` | Birimi olmayan bir sabit ekler. |
| `talon.fin = LiftingSurface(attach_to=talon.fuselage)` | Bir bileşen ekler. |
| `talon.flag = Marker(attach_to=talon.crate)` | Bir eklentinin bir bileşenle ilgili verisini ekler; burada [hata ayıklama eklentisinin](https://pypi.org/project/setuav-debug-plugin/) bir işareti. |
| `talon.cruise = LevelFlight()` | Bir analiz ekler. |
| `talon.limit = Constraint(talon.mass < Mass.kg(2))` | Bir kısıt ekler. |
| `del talon.fin` | Bunlardan birini kaldırır. |
| `talon.mass` | Uçağın kütlesi. |
| `talon.cg.x` | Ağırlık merkezi; `x`, `y` ve `z`, **Araç**'ta gösterildiği gibi. |
| `talon.problems()` | Studio'nun **Sorunlar** penceresinin proje için gösterdikleri. |

Bileşenlerin, eklenti verilerinin ve sabitlerin adları
[formüllerin kullandığı adlardır](parametric-model.md#names-a-formula-can-use);
analizlerinki de aynı biçimdedir: **Level Flight**, `talon.level_flight` olur.
`print(talon)` adları, `print(talon.main_wing)` bir bileşenin alanlarını birimleri ve
formülleriyle listeler.

Betiğin eklediği, Studio'da betikteki adıyla, yazıldığı gibi görünür. `name=` onu başka bir
adla gösterir; bu ad formüllerde aynı ada karşılık gelmelidir:

```python
talon.rear_fin = LiftingSurface(attach_to=talon.fuselage)  # rear_fin
talon.rear_fin = LiftingSurface(attach_to=talon.fuselage, name="Rear Fin")  # Rear Fin
```

Sonradan yeniden adlandırmak için `name` değerini değiştirin. Bileşen veya analiz artık
betiklerde ve formüllerde yeni adını taşır, onu kullanan formüller de buna uyar:

```python
talon.fuselage.name = "Main Body"  # from here on, talon.main_body
```

Hiçbir şeye karşılık gelmeyen bir ad, değer verilirken de hatadır:
`talon.main_wing.spn = 1200` ve `talon.half_spn = 750` hiçbir şeyi değiştirmez.

`talon.find(LiftingSurface)`, adları ne olursa olsun bütün taşıyıcı yüzeyleri verir; her
projede çalışan betikler içindir. Betiğin ekleyebildiği her türü alır.

`copy()`, aynı tasarımı ve analizleri taşıyan, kendi başına değişen bir proje verir.
Sonuçları ve çıktıları almaz; `save("name.suav")` ona bir dosya verene kadar dosyası
yoktur.

### Birimler {#units}

`Length.mm(700)` bir uzunluktur; bir uzunluğun `.mm`, `.m` veya `.inch` değeri onun o
birimdeki sayısıdır:

```python
talon.main_wing.span = Length.m(1.4)
print(talon.main_wing.span)  # 1400.0 mm
print(talon.main_wing.span.inch)  # 55.118...
talon.main_wing.span = Mass.kg(3)  # an error
```

Birimsiz yazılan bir sayı, Studio'nun o büyüklüğü sakladığı birimdedir: mm, g, dm², m/s,
derece ve irtifa için m. `talon.main_wing.span = 1400` ile `Length(1400)` aynı uzunluktur.
**Ayarlar**'da seçilen birimler betiğin anlamını değiştirmez.

Uzunluklar uzunluk olarak hesaplanır: `Length.m(1) + Length.mm(5)` bir uzunluktur, iki
uzunluğun çarpımı bir alandır, bir uzunluğa kütle eklemek hatadır. Kuvvet ile uzunluğun
çarpımı tork, güç ile sürenin çarpımı enerjidir. Tork ile dönme hızının çarpımını sayılarla
yazın: `Power.W(torque.N_m * rad_per_s)`.

`Length`, `Area`, `Volume`, `Mass`, `Density`, `Inertia`, `Angle`, `Velocity`,
`Altitude`, `Distance`, `Duration`, `Frequency`, `Force`, `Torque`, `Pressure`,
`Power`, `Energy`, `SpecificEnergy`, `Voltage`, `Current`, `Capacity`, `Resistance`
ve `WingLoading`, `setuav_studio` paketinden gelir.

### Formüller {#formulas}

`Formula`, bir değerin nasıl hesaplandığını saklar ve alan onu izler:

```python
talon.main_wing.span = Formula(2 * talon.half_span)  # follows half_span
talon.main_wing.span = 2 * talon.half_span  # the value as it is now
```

Değerler projenin kendi değerleridir. Formülde `Formula.max`, `min`, `sqrt`, `exp`, `log`,
`sin`, `cos`, `tan`, `asin`, `acos` ve `atan` kullanılabilir; Python'ın kendi `max` ve `min`
fonksiyonları değerlerden birini, `math.sqrt` bir sayı verir, bu yüzden verdikleri diğer
değerleri izlemez.

### Türler ve seçenekler {#types-and-choices}

Bileşen türleri `setuav_studio.components`, eklentilerin onlara ekledikleri ve `Constraint`
`setuav_studio.records`, analizler `setuav_studio.analyses` içindedir.
`dir(setuav_studio.records)`, kurulu eklentilerinkilerle birlikte hepsini listeler.

```python
from setuav_studio.components import LiftingSurface, TipCap

talon.fin = LiftingSurface(attach_to=talon.fuselage, span=Length.mm(300))
talon.fin_tip = TipCap(attach_to=talon.fin, shape=TipCap.shape.raked)
```

Bileşen, araç çubuğunun oluşturduğu gibi, verilen değerlerle oluşturulur; diğerleri
varsayılanlarını korur. Değerlerden biri kabul edilmezse hiçbir şey eklenmez. Seçenekli bir
alan, türünün seçeneklerinden birini alır, örneğin `TipCap.shape.raked`;
`print(TipCap.shape)` bunları listeler.

### Kataloglar {#catalogs}

Seçilebilecekler `setuav_studio.catalog` içindedir: kanat profilleri, motorlar, pervaneler
ve eklentilerin ekledikleri. `search`, bütün sözcükleri içeren kayıtları verir:

```python
from setuav_studio.catalog import airfoils, motors, propellers

for motor in motors.search("sunnysky 2216"):
    print(motor, motor.kv, motor.mass, motor.max_current)

talon.propulsor.motor = motors.search("sunnysky 2216")[0]
talon.propulsor.propeller = propellers.search("apc 10x4.7")[0]
talon.main_wing.sections[0].tip_airfoil = airfoils.search("sd7037")[0]
```

İtki ünitesi seçilenin değerlerini saklar: `talon.propulsor.motor_kv`. Küçük bir kataloğun
kayıtlarının adları da vardır, örneğin hata ayıklama eklentisinde `markers.red_small`;
`print(markers)` bunları listeler.

### İşlemler {#operations}

Studio'nun ve eklentilerinin bir projeye, değer vermenin ötesinde yaptıkları, projeyi alan
fonksiyonlardır:

```python
from setuav_studio.operations import lifting_surface

lifting_surface.split_section(talon, component=talon.main_wing, index=0)
```

`print(lifting_surface)`, bunları aldıklarıyla birlikte listeler.

### Çıktılar {#outputs}

Dosya oluşturan bir eklenti işlemi, oluşturduğu çıktıyı verir; Studio onu **Çıktılar**
altında gösterir. Hata ayıklama eklentisinde deneyebileceğiniz bir tane vardır:

```python
from setuav_studio.operations import debug

job = debug.make_files(talon, name="Sample Files")

print(job)  # all it gave
print(job.total_mass, job.making_time.s)
job.save_files("sample files")  # those of each step in a folder of its name
```

Hata çıktısı hangi adımda olduğunu söyler. Çıktı bundan sonra projenindir: sonraki
betiklerde de `talon.sample_files` odur, `del talon.sample_files` onu büyük olabilen
dosyalarıyla birlikte siler. Alınmış bir adla gelen çıktıya numara verilir.

## Analizler {#analyses}

Bir analiz, **Analizler** altında eklenen gibi projeye aittir:

```python
from setuav_studio.analyses import ControlDeflection, LevelFlight

talon.cruise = LevelFlight(payload=Mass.g(200))
talon.cruise.v_max = Velocity.m_s(30)
result = talon.cruise.run()

talon.roll = ControlDeflection(control_surface=talon.aileron)
```

`run()`, tasarımı o anki haliyle analiz eder, sonucu projede saklar ve verir;
`talon.cruise.result` en sonuncusudur. `timeout`, verilen saniye dolunca çalışmayı durdurur.
Aynı `LevelFlight(...)` birden çok projeye verilebilir; her biri kendi analizini alır.

`run_all([first.cruise, second.cruise])`, bir veya birden çok projenin analizlerini aynı anda,
her birini kendi sürecinde çalıştırır ve sonuçları aynı sırayla verir. `workers`, aynı anda
kaç tanesinin çalışacağını belirler; verilmezse bilgisayarın mantıksal işlemcilerinin yarısı
kullanılır. Her biri bitince bir satır yazılır: `cruise (2 of 4) done`.

Hata veren bir analiz diğerlerini durdurmaz. Nedeni yazılır ve sonucun `error` değerinde
bulunur. Sonucun değerleri `Failed` olur: tablo onları böyle gösterir, grafik dışarıda
bırakır, biriyle hesap yapmak betiği nedenini söyleyerek durdurur. `row.failed`, dışarıda
bırakılacak satırları bildirir:

```python
best = max((row for row in table if not row.failed), key=lambda row: row.endurance)
```

### Sonuçlar {#results}

```python
print(result)  # all of its summary
print(result.stall_speed.km_h)
print(result.max_endurance.h)

table = result.tables.level_flight
for row in table:
    print(row.velocity.m_s, row.power_required.W)
```

Studio'da birimi olan bir büyüklüğün değeri birimiyle gelir. Diğerleri, `print(result)`
çıktısındaki birimde düz sayılardır, örneğin % cinsinden statik marj.

Dengede olmayan bir uçak gibi, sonucu göründüğünden farklı kılan şeyler, analiz bitince onu
çalıştıran betik satırıyla birlikte yazılır. Birkaçı aynı anda çalıştırıldıysa hangileri
olduğunu söyler: `cruise (1, 3 of 4)`. `result.warnings` aynısını metin olarak verir.

`print(table)`, bir tabloyu birimleriyle ve Studio'nun sonuçları gösterdiği basamak sayısıyla
yazar. `table.to_csv("cruise.csv")` onu bir dosyaya yazar.

### Tablolar ve grafikler {#tables-and-charts}

Bir `Table`, betiğin topladığı değerleri sütunlarının adlarıyla tutar. `Column`, bir sütuna
gösterileceği başlığı verir:

```python
from setuav_studio import Chart, Column, Curve, Table, plot, save

table = Table(
    "Effect of the span",
    span=Column("Wing span", spans),
    stall=Column("Stall speed", stalls),
    mass=masses,
)
chart = Chart(
    "Stall and mass",
    x=table.span,
    curves=[
        Curve(table.stall, color="#ef4444"),
        Curve(table.mass, label="Mass", style=Curve.style.dashed, axis=Curve.axis.right),
    ],
)

plot(chart)  # shows it in a window of its own
save(chart)  # keeps it in the project
save(table)
```

`curves` bir sütunu olduğu gibi de alır, `curves=[table.stall]`, bir analiz tablosunun
sütunlarını da: `Chart("Power", x=cruise.velocity, curves=[cruise.power_required])`. Bir
grafiğin bütün sütunları aynı tablodandır; karşılaştırılacakları bir `Table` içinde
toplayın. Eksenlerin başlığı sütunlar ve birimleridir ya da `x_label`, `y_label` ve sağdaki
eksen için `y2_label` ile verilir. `valid`, doğru ve yanlış değerlerden oluşan bir
sütundur; yanlış olduğu yerlerde grafik gölgelenir.

`plot`, grafiği Studio'da ve dışında [Matplotlib](https://matplotlib.org) ile gösterir;
penceresi siz kapatana kadar açık kalır. `chart.to_png("stall.png")` aynısını bir dosyaya
yazar.

`save` hiçbir şey açmaz. Veriyi etkin projede saklar; Studio onu betiğin altında listeler,
bir analizinki gibi gösterir ve düzenler. Grafik, tablosuyla birlikte saklanır. Aynı
başlıklı ikinciye numara verilir.

## Kısıtlar {#constraints}

```python
from setuav_studio.records import Constraint

talon.weight_limit = Constraint(talon.mass < Mass.kg(2))
talon.cubic_loading = Constraint(talon.mass / talon.main_wing.area**1.5 <= 13)

print(talon.weight_limit.passed, talon.weight_limit.message)
```

Kısıt, projenin değerleri arasında tek bir karşılaştırmadır; bir aralık iki kısıttır.
`severity=Constraint.severity.error`, kısıt sağlanmadığı sürece Studio'nun onu hata olarak
bildirmesini sağlar.
