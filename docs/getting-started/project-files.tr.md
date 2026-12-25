# Proje Dosyaları

Bir Setuav projesi tek bir `.suav` dosyasıdır: projenin `project.json` dosyasını ve
çıktılarının dosyaları gibi, Studio'nun onunla birlikte sakladığı dosyaları içeren bir zip
arşivi. Bir çıktının dosyaları oluşturulur oluşturulmaz proje dosyasına yazılır, projenin
geri kalanı **Kaydet**'i bekler; kaydedince, sildiğiniz çıktıların dosyaları da atılır.

**Dosya** menüsü projeleri oluşturur, açar ve kaydeder; **Farklı Kaydet…** projeyi başka bir
dosyaya yazar ve onunla devam eder. Bir `.suav` dosyasına çift tıklayınca Studio'da açılır,
bkz. [Kurulum](installation.md#open-suav-files); yolunu komut satırında vermek de onu açar.

Studio, proje klasörü veya tek başına bir `project.json` açmaz. Eski bir Studio'nun
kaydettiği projeyi açmak için `project.json` dosyasını `<project>.suav` adlı bir zip
dosyasına koyun.

Siz dosyayı açtıktan veya kaydettikten sonra başka bir program onu değiştirdiyse **Kaydet**
önce sorar: **Farklı Kaydet…** projenizi başka bir dosyaya yazar, **Üzerine Yaz** o
değişikliğin yerine projenizi koyar.

## Çökmeden sonra {#after-a-crash}

Projede kaydedilmemiş değişiklik varken Studio bunları 2 dakikada bir kendi verileri
arasındaki bir kurtarma dosyasına yazar; proje dosyanıza dokunmaz. Projeyi kaydedince veya
kapatınca kurtarma dosyası silinir. Studio bir çökmeden sonra başlayınca değişiklikleri
kurtarmayı (**Kurtar**), silmeyi (**Sil**) veya daha sonra yeniden sormayı (**Sonra**)
önerir. Kurtarılan proje siz kaydedene kadar kaydedilmemiş kalır. Hiç kaydedilmemiş bir
projede oluşturulan çıktının dosyaları kurtarılmaz; çıktıyı yeniden oluşturun.

## Proje biçimi sürümü {#project-format-version}

Her proje dosyası, `1.1` gibi biçim sürümünü ve onu kaydeden Studio'nun sürümünü tutar.
Studio kendi ana biçim sürümündeki dosyaları açar.

| Dosya | Sonuç |
|---|---|
| Aynı ana sürüm, aynı veya daha eski alt sürüm | Normal açılır. |
| Aynı ana sürüm, daha yeni alt sürüm | Uyarıyla açılır: bu Studio'nun bilmediği veriler kaydedince kaybolabilir. |
| Başka ana sürüm | Açılmaz; ileti biçimi ve onu kaydeden Studio'yu söyler. |
| Biçim sürümü yok | Açılmaz; ileti, dosyadaki artık kullanılmayan ayarları listeler. |

Studio ve her eklenti, kendi verilerinin sürümünü de dosyada tutar. Proje açılınca eski
veriler adım adım güncellenir; dosyanın kendisi siz kaydedince değişir. Kurulu olmayan bir
eklentinin verisi, eklenti kurulana kadar olduğu gibi kalır. Sizinkinden daha yeni bir Studio
veya eklentiyle kaydedilmiş proje salt okunur açılır; ileti neyin güncelleneceğini söyler.
