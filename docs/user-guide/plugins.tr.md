# Eklenti Yöneticisi

Eklentileri görmek, açıp kapatmak, kurmak, güncellemek veya kaldırmak için
**Araçlar → Eklenti Yöneticisi…** penceresini açın.

**Eklentiler** tablosunun her satırı bir eklentinin sürümünü, nereden geldiğini ve durumunu
gösterir:

- **Yerleşik**: Setuav Studio ile gelir.
- **Kurulu**: Eklenti Yöneticisi'nden veya `setuav-studio plugin install` ile
  kurulmuştur.
- **Ortam**: Studio'nun çalıştığı Python ortamındaki bir pakettir.
- **Geliştirme**: **Geliştirme Klasörleri** altındaki bir klasörden yüklenmiştir.

**Etkin** onay kutusu eklentiyi açar veya kapatır. Başka bir Studio sürümü için yapılmış
eklenti **Uyumsuz** olarak listelenir ve etkinleştirilemez; ipucu hangi sürümleri
gerektirdiğini söyler. Etkin olduğu halde başlatılamayan eklenti **Başarısız** olarak
listelenir; nedeni ipucunda ve **Sorunlar** altındadır.

## Kurma, güncelleme ve kaldırma {#installing-updating-and-removing}

- **Eklenti Kur…**, bir paket adını (istenirse `acme-uav-tools>=1.2` gibi bir sürümle) veya
  bir wheel dosyasını sorar. Studio onu ve gerektirdiklerini indirir ve etkinleştirir.
- **Eklentileri Güncelle**, kurulu bütün eklentileri bu Studio'ya uyan en yeni sürüme
  günceller. Değişen eklentiler durur ve yeni sürümleriyle yeniden başlar; proje açık
  kalır.
- **Eklentiler** başlığının sonundaki çöp kutusu düğmesi, seçili kurulu eklentiyi yalnızca
  onun gerektirdiği paketlerle birlikte kaldırır.

Studio, [kendi sürümlerine](interface.md#updates) baktığı gibi, günde bir kez eklentilerin
yeni sürümlerine bakar: durum çubuğundaki **Güncelleme var** bunları bildirir, **Sürüm** de
yeni sürümü gösterir, örneğin `1.2.0 (1.3.0 var)`.

Bunlar arka planda çalışır; pencere biri bitene kadar bekler ve açık kalır. Analiz gibi bir
görev çalışırken eklentiler güncellenmez veya kaldırılmaz. Derlenmiş modül içeren bir
eklenti güncellendikten sonra Studio'nun yeniden başlatılması gerekir; ileti bunu söyler.
Studio'nun kendisinin kullandığı bir paketin başka bir sürümünü gerektiren eklenti
kurulmaz; ileti hangi paket ve sürüm olduğunu söyler. Studio yalnızca wheel olarak
yayımlanan paketleri kurar, kaynaktan derlemez.

Kurulu eklentiler, Studio'nun kendi paketlerinden ayrı olarak, veri klasörünün `plugins`
klasöründedir. Studio güncellendikten sonra **Sorunlar**, onları bir kez güncellemenizi
ister.

## Eklenti gerektiren projeler {#projects-that-need-plugins}

Kaydedilen bir proje kullandığı eklentileri listeler. Kurmadığınız bir eklentiyi gerektiren
proje açılınca Studio onu kurmayı önerir; **Kur**, Eklenti Yöneticisi'ni açar ve eklentiyi
orada kurar. Eklenti olmadan da proje açılır ve eklentinin verisini korur; durum çubuğu
eksik eklentinin adını verir.

## Geliştirme klasörleri {#development-folders}

**Geliştirme Klasörleri**, Studio'nun kaynağından yüklediği eklenti projelerini her satırda
bir klasör olacak şekilde listeler; **Klasör Ekle…** ve **Klasörü Kaldır** listeyi
değiştirir. Bir klasörü kaldırmak eklentilerini hemen devre dışı bırakır; yeniden eklemek o
anki kaynağını yükler. **Eklentiler** başlığının sonundaki yenileme düğmesi yeniden arar.

İçe aktarma, uyumluluk ve etkinleştirme hataları **Sorunlar** altında görünür; bu bölüm
yalnızca bir sorun varken gösterilir. Studio bir eklentiyi yüklerken veya etkinleştirirken
kapanırsa eklenti bir sonraki başlangıçta devre dışı bırakılır ve orada listelenir; yeniden
denemek için onu tekrar etkinleştirin. Devre dışı bir eklenti hiç yüklenmez.

## Komut satırından {#from-the-command-line}

Aynı işlemler kullanıcı arayüzü olmadan da yapılır:

```console
setuav-studio plugin list
setuav-studio plugin install acme-uav-tools
setuav-studio plugin update
setuav-studio plugin remove acme-uav-tools
setuav-studio plugin disable com.acme.uav-tools
```

`plugin list`, hiçbirini yüklemeden her eklentinin etkin, devre dışı veya uyumsuz olduğunu
gösterir.

Windows'ta komut, Studio'nun kurulum klasöründeki `setuav-studio.exe` dosyasıdır; kısayollar
yanındaki `Setuav Studio.exe` dosyasını başlatır.

Eklenti geliştirmek için bkz. [Geliştirici belgeleri](../developer/index.md).
