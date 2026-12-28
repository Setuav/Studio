# İtki Analizleri

Projedeki itki ünitelerinin ve bataryaların oluşturduğu güç aktarımını üç analiz çözer: **Gaz
Taraması**, **Hava Hızı Taraması** ve **İtki Çalışma Noktası**. Motorları, pervaneleri ve
batarya paketlerini birlikte çözmek için [PyThrust](https://setuav.github.io/PyThrust/) paketini
kullanırlar. [Uçuş Performansı](flight-performance.md) aynı güç aktarımını kullanır. Bileşenler
[İtki Bileşenleri](../modeling/propulsion-components.md) sayfasında anlatılır.

## Güç aktarımı modeli {#powertrain-model}

İtki analizleri projedeki her itki ünitesini ve her bataryayı alıp tek bir güç aktarımı kurar:

- Bütün batarya paketleri tek bir baraya paralel bağlanır. Aynı baraya bağlanamayan paketler,
  örneğin seri sayıları farklı olanlar, analizi hatayla durdurur.
- Bütün itki üniteleri bu baradan beslenir ve aynı gazda çalışır. Simetriği alınan bir itki
  ünitesi iki sayılır; bir batarya, simetriği alınan bir bileşende de bir kez sayılır.
- Her itki ünitesinin itkisi, **İtki Yönü** ne olursa olsun ileri itki sayılır.
- Bara gerilimi, toplam akım paketlerin direncinden geçtikçe düşer.

Bir analiz en az bir batarya ve bir itki ünitesi, her itki ünitesi de bir motor ve bir pervane
gerektirir.

Studio, PyThrust'a şu girdileri verir:

- **Motor**: Hız Sabiti (KV), Sargı Direnci (Rm), Boşta Akım (I0) ve En Yüksek Akım. PyThrust
  bunları bir DC motor modelinde kullanır: KV'den zıt EMK, sabit bir sargı direnci ve sabit bir
  boşta akım. Motora uygulanan gerilim, gaz ile batarya geriliminin çarpımıdır. Studio, hız
  kontrolcüsü için direnç veya akım sınırı vermez.
- **Pervane**: Çap, Hatve, Pala Sayısı ve katalog kaydının itki ve güç katsayısı tablosu. Tabloya
  devir ve ilerleme oranı \(J = V / (n D)\) ile bakılır; burada \(V\) hava hızı, \(n\) saniyedeki
  devir olarak mil hızı, \(D\) çaptır.
- **Batarya**: her paket, deşarj derinliğine göre açık devre gerilimi ve direnç eğrileriyle çalışan
  bir eşdeğer devre modelidir; kapasitesi, şarj gerilimi, kesme gerilimi ve sürekli akım sınırıyla
  birlikte, analizin **Batarya Şarj Durumu** değerinde hesaplanır.

PyThrust ardından, gazla ölçeklenen bara geriliminin sürdüğü motorun, pervanenin çektiği torku
verdiği devri bulur. Modeller için
[PyThrust belgelerine](https://setuav.github.io/PyThrust/) bakın.

### Uygulanabilir noktalar {#feasible-points}

PyThrust bir denge devri bulursa ve hiçbir sınır aşılmazsa nokta uygulanabilirdir: motor akımı **En
Yüksek Akım** değerini geçmez, her batarya hücresi sürekli akımı içinde ve kesme geriliminin
üstünde kalır, pervane katsayıları geçerlidir. Örneğin düşük gazda ve yüksek hava hızında
pervanenin çalışma noktası yoktur ve nokta uygulanabilir değildir.

### Toplamlar ve verimler {#totals-and-efficiencies}

Birden çok itki ünitesi varsa itki, güç ve akım toplamdır. Devir ve ilerleme oranı, itki
ünitelerinin ortalamasıdır. Verimler, toplanmış güçlerin oranlarıdır:

- **Pervane Verimi** = itki × hava hızı / mil gücü
- **Motor Verimi** = mil gücü / motorun elektrik gücü
- **Sistem Verimi** = itki × hava hızı / batarya gücü

Hava hızı sıfırken itki iş yapmadığından pervane ve sistem verimi 0'dır.

## Analizler {#analyses}

Bir analizin nasıl ekleneceği ve çalıştırılacağı için bkz. [Analizler](index.md). Üçü de şu
parametreleri paylaşır:

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| İrtifa | m | 0 | Uçuş irtifası. −500 ile 25000 arasında. |
| Sıcaklık | °C | 15 | Ortam havasının sıcaklığı. −50 ile 60 arasında. Hava yoğunluğu, **İrtifa** değerindeki ISA basıncından ve bu sıcaklıktan hesaplanır. |
| Batarya Şarj Durumu | % | 100 | Her paketin hesaplandığı şarj durumu. 1 ile 100 arasında. |

### Gaz Taraması {#throttle-sweep}

Güç aktarımını tek bir hava hızında, bir gaz aralığı için çözer.

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| Hava Hızı | m/s | 15 | Sabit hava hızı. 0 ile 200 arasında. |
| En Düşük Gaz | % | 10 | İlk gaz. 1 ile 100 arasında. |
| En Yüksek Gaz | % | 100 | Son gaz. 1 ile 100 arasında. **En Düşük Gaz** değerinden küçük olamaz. |
| Gaz Adımı | % | 5 | Gaz artışı. 1 ile 50 arasında. |

### Hava Hızı Taraması {#airspeed-sweep}

Güç aktarımını tek bir gazda, bir hava hızı aralığı için çözer.

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| En Düşük Hava Hızı | m/s | 0 | İlk hava hızı. 0 ile 200 arasında. |
| En Yüksek Hava Hızı | m/s | 35 | Son hava hızı. 0.5 ile 200 arasında. **En Düşük Hava Hızı** değerinden küçük olamaz. |
| Hava Hızı Adımı | m/s | 1 | Hava hızı artışı. 0.1 ile 20 arasında. |
| Gaz | % | 100 | Sabit gaz. 1 ile 100 arasında. |

### İtki Çalışma Noktası {#propulsion-operating-point}

Güç aktarımını tek bir hava hızı ve tek bir gaz için çözer.

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| Hava Hızı | m/s | 18 | Hava hızı. 0 ile 200 arasında. |
| Gaz | % | 75 | Gaz. 1 ile 100 arasında. |

Taramalar en düşükten en yükseğe adım adım ilerler. En yüksek değer, bir adıma denk gelirse
taramaya girer.

## Sonuçlar {#results}

### Performans tablosu {#performance-table}

Her analiz, her nokta için bir satırı olan tek bir tablo üretir: **Performans**.

| Sütun | Birim | Açıklama |
|---|---|---|
| Gaz veya Hava Hızı | % veya m/s | Taranan değer: Gaz Taraması için **Gaz**, diğer ikisi için **Hava Hızı**. |
| Devir | RPM | Motorun denge devri. |
| İtki | N | Toplam itki. |
| Elektrik Gücü | W | Batarya barasından çekilen güç. |
| Akım | A | Batarya barasından çekilen akım. |
| Batarya Gerilimi | V | Yük altındaki bara gerilimi. |
| İlerleme Oranı (J) | — | Pervanenin ilerleme oranı. |
| Sistem Verimi | — | İtki gücü / batarya gücü. |
| Pervane Verimi | — | İtki gücü / mil gücü. |
| Motor Verimi | — | Mil gücü / motorun elektrik gücü. |
| Uygulanabilir | — | Noktanın uygulanabilir olup olmadığı. |
| %20 Şarja Kadar Süre | min | Bu noktadaki batarya gücüyle, ilk paket %20 şarj durumuna ininceye ya da bir paket daha önce kesme gerilimine veya akım sınırına ulaşıncaya kadarki deşarj süresi. Yalnızca **Batarya Şarj Durumu** %20'nin üstündeyken gösterilir. |

### Grafikler {#plots}

Bütün grafiklerin x ekseninde taranan değer vardır. Uygulanabilir olmayan noktaların bulunduğu
aralıklar gölgelenir.

| Grafik | Eğriler |
|---|---|
| İtki | İtki Kuvveti (N) |
| Batarya Yükü | Sol eksende Batarya Gücü (W), sağ eksende kesik çizgiyle Batarya Akımı (A) |
| Devir | Denge Devri (RPM) |
| Verim | Sistem Verimi, Pervane Verimi, Motor Verimi (—) |

### Özet {#summary}

Özet, uygulanabilir noktaları sayar ve değerleri yalnızca bu noktalardan verir.

| Öğe | Birim | Açıklama |
|---|---|---|
| Uygulanabilir Nokta | — | Uygulanabilir noktaların sayısı. |
| Toplam Nokta | — | Taramadaki noktaların sayısı. |
| En Yüksek İtki | N | En yüksek itki. |
| Tepe Gücü | W | En yüksek batarya gücü. |
| Tepe Akımı | A | En yüksek batarya akımı. |
| En Yüksek Devir | RPM | En yüksek devir. |
| En Yüksek Sistem Verimi | — | En yüksek sistem verimi. |
| En Verimli Gaz veya En Verimli Hava Hızı | % veya m/s | Sistem veriminin en yüksek olduğu taranan değer. |
| Statik İtki | N | Sıfır ilerleme oranındaki en yüksek itki. Yalnızca uygulanabilir bir nokta sıfır hava hızındayken gösterilir. |
| %20 Şarja Kadar Süre | min | Yalnızca tek bir nokta için, **Batarya Şarj Durumu** %20'nin üstündeyken gösterilir. |

Uygulanabilir nokta yoksa özet yalnızca **Uygulanabilir Nokta** ve **Toplam Nokta** satırlarını
gösterir.
