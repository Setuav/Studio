# Geliştirici Kılavuzu

Eklentiler, Setuav Studio'yu genişleten Python paketleridir. Bir eklenti bileşen
türleri ve düzenleyicilerini, analizler, çıktılar, betikler için işlemler ve
kataloglar, paneller, araç çubuğu öğeleri, menü komutları, ayar sayfaları ve Proje
Gezgini'ne düğümler ekleyebilir. `src/plugins/` içindeki yerleşik eklentiler de aynı
arayüzü kullanır; en küçükleri `src/plugins/flight_performance/` eklentisidir.

- [Eklenti Yazma](writing-a-plugin.md), analiz ekleyen eksiksiz bir eklenti
  hazırlar.
- [Paketleme ve Yayımlama](publishing.md), eklentiyi bir wheel paketi yapar ve
  paylaşır.
- [API Başvurusu](api.md), `StudioAPI`'nin sunduklarını listeler.
- [0.4'teki Eklenti Değişiklikleri](plugin-changes-0.4.md), 0.3 için yapılmış bir
  eklentide neyin değişeceğini anlatır.

## Eklentinin yaşam döngüsü {#plugin-lifecycle}

Eklenti, `id` değeri ve `activate(api)` metodu olan bir nesnedir. Studio onu
başlarken etkinleştirir; eklenti de katkılarını kendisine verilen `StudioAPI`
üzerinden kaydeder. Eklenti devre dışı bırakılınca veya kaldırılınca Studio,
`activate` sırasında kaydettiği her şeyi geri alır; isteğe bağlı `deactivate(api)`,
Studio'nun göremediklerini bırakır. Studio kapanırken eklentileri devre dışı
bırakmaz; kaydedilmesi gereken bir şeyi oraya koymayın.

```mermaid
sequenceDiagram
    participant Studio
    participant Plugin
    Studio->>Studio: yerleşik eklentileri, geliştirme klasörlerini ve giriş noktalarını bulur
    Studio->>Plugin: activate(api)
    Plugin->>Studio: panelleri, araç çubuğu öğelerini, çözücüleri, ... kaydeder
    Note over Studio,Plugin: eklentinin katkıları kullanımda
    Studio->>Plugin: devre dışı kalınca veya kaldırılınca, varsa deactivate(api)
    Studio->>Studio: activate sırasındaki bütün kayıtları geri alır
```

## Bulma ve yükleme {#discovery-and-loading}

### Kurulu paketler {#installed-packages}

Studio, Eklenti Yöneticisi'nden veya `setuav-studio plugin install` ile kendi eklenti
ortamına kurulan eklentileri ve içinde çalıştığı Python ortamındakileri etkinleştirir.
Giriş noktasını paketin `pyproject.toml` dosyasında bildirin:

```toml
[project]
name = "acme-uav-tools"
version = "1.0.0"
dependencies = ["setuav-studio>=0.4,<0.5"]

[project.entry-points."setuav_studio.plugins"]
"com.acme.uav-tools" = "acme_uav_tools.plugin:AcmePlugin"
```

Hedef, şunları olan bir eklenti sınıfı veya nesnesi olabilir:

- `id`: ters alan adı biçiminde, değişmeyen kimlik.
- `requires`: isteğe bağlı; bu eklentiden önce etkin olması gereken eklentilerin
  kimlikleri (demet).
- `icons`: isteğe bağlı; `<name>.svg` adlı SVG ikonlarının bulunduğu klasörün, eklenti
  modülüne göre yolu.
- `translations`: isteğe bağlı; eklentinin [çevirilerinin](writing-a-plugin.md#translate-it)
  bulunduğu klasörün, aynı şekilde belirtilen yolu.
- `activate(api)` ve isteğe bağlı olarak `deactivate(api)`.

`setuav-studio` gereksinimi, eklentinin çalıştığı Studio sürümlerini belirtir. Studio
başka bir sürüm isteyen eklentiyi listeler ama etkinleştirmez; nedenini Eklenti
Yöneticisi'nde **Sorunlar** altında bildirir.

### Geliştirme klasörleri {#development-folders}

Bir eklenti üzerinde çalışırken proje klasörünü Eklenti Yöneticisi'nde **Geliştirme
Klasörleri** altına ekleyin. Studio böylece eklentiyi kurmadan, kaynağından yükler;
projede `src/` varsa oradan.

### Başlangıç ve etkinleştirme {#startup-and-activation}

Studio başlarken sırasıyla yerleşik eklentileri, geliştirme klasörlerini ve kurulu
giriş noktalarını toplar, her `id` için ilk eklentiyi alır, bunları `requires`
değerlerine göre topolojik olarak (bağımsız olanları `id` değerine göre alfabetik)
sıralar ve `activate(api)` metotlarını çağırır. Katkılar ancak etkinleştirme bitince
kullanılabilir olur.

### Temizlik {#cleanup}

Studio, bir eklentinin `activate` metodu çalışırken `StudioAPI` ve `api.ui` üzerinden
yaptığı her `register_*` çağrısını ve olay aboneliğini kaydeder; eklenti devre dışı
bırakıldıktan sonra, `activate` hata verirse hemen, bunları sondan başa doğru geri
alır. Sonradan başka bir eklentinin değiştirdiği kayda dokunmaz; eklentinin yerine
geçtiği bileşen türü geri gelir. Başkalarının dinleyicilerinin `activate` sırasında
çalışırken kaydettikleri kendilerinde kalır. Eklentinin `id` değeri altında
`set_problems` ile bildirilen sorunlar ve eklentinin ikonları ve çevirileri de kaldırılır.

Gerisini `deactivate(api)` içinde bırakın: doğrudan görüntüleyiciye çizilen katmanlar,
açık pencereler, iş parçacıkları ve `activate` bittikten sonra, örneğin bir araç
çubuğu geri çağrısından veya proje açılınca kaydedilenler.

### Projenin gereksinimleri {#project-requirements}

Bir proje kaydedilirken Studio, gerektirdiği eklentileri `plugins` altında
`{"id": ..., "version": ">=1.2.0", "package": "acme-uav-tools"}` biçiminde listeler.
Projede eklentinin kaydettiği türde bir bileşen, kaydettiği türde bir kayıt,
kaydettiği çözücünün bir analizi veya projenin ya da bir bileşenin `extensions`
alanında eklentinin `id` değeri altında veri varsa o eklenti gereklidir; bir
eklentinin proje verisini orada, `id` değeri altında (veya `<plugin id>:<name>` adlı
kayıtlar olarak) tutun. Yerleşik eklentiler listelenmez.

Yalnızca Studio'nun eklenti ortamına kurulu eklentiler `package` değerini yazar;
geliştirme klasöründen yüklenen bir eklenti yayımlanmamış olabilir.

Eksik, eski, devre dışı veya yüklenememiş bir eklenti proje sorunu olarak bildirilir,
proje yine de açılır. Projenin `extensions` alanında verisi olup `plugins` listesinde
bulunmayan eklenti de böyle bildirilir; Studio eklentileri listelemeye başlamadan önce
kaydedilen projelerde olduğu gibi. Proje kaydedilince listeye girer. Eklenti hiç kurulu
değilse ve kaydında bir paket adı varsa Studio, `package` paketini `version` sürümüyle
kurmayı önerir. Bir proje dosyası herkesten gelebileceği için yalnızca düz bir paket
adını önerir; URL veya yol önermez.

Bir eklenti `provides = {"com.acme.uav-tools": "1.2.0"}` de bildirebilir; buradaki
anahtar, başka bir eklentinin `requires`, bir projenin de `plugins` içinde
listeleyebileceği bir yetenektir.

### Hata durumları {#failure-scenarios}

- İçe aktarma veya giriş noktası hatası günlüğe yazılır ve eklenti atlanır.
- `activate` içindeki bir hata yalıtılır; diğer eklentiler yine başlar.
- Aynı eklenti kimliği ikinci kez gelirse, ilk başarılı etkinleştirmeden sonra
  yok sayılır.

Studio bu hataları, Eklenti Yöneticisi'nde gösterilen yükleme sorunları olarak
kaydeder. Eklentiler, arayüz kaydetmeden önce isteğe bağlı bağımlılıklarını denetlemeli
ve ne yapılacağını söyleyen hataları `api.show_status` ile bildirmelidir.

## Ayrı bir süreç {#a-process-of-its-own}

Ayrı bir süreçte pencere açan veya orada başka uzun işler yürüten bir eklenti, süreci
`setuav_studio.plugin.module_command` ile başlatır:

```python
import subprocess

from setuav_studio.plugin import module_command

subprocess.Popen(module_command("acme_tools.viewer", str(path)))
```

Modül, argümanları `sys.argv[1:]` içinde olmak üzere `__main__` olarak çalışır;
Studio'nun Python'unu kullanır, kurulu eklentiler ve geliştirme klasörleri içe
aktarılabilir. Bunu `sys.executable` yerine kullanın: paketlenmiş Studio'da o, bir
Python değil Studio'nun kendisidir.

## Eklentiyi test etme {#testing-a-plugin}

`setuav-studio plugin new` ile oluşturulan projenin kullandığı yardımcılar
`setuav_studio.testing` içindedir. Qt olmadan içe aktarılır.

- `studio(ui=False)`: eklentisi olmayan yeni bir Studio; `ui=True` bir kullanıcı
  arayüzü bağlar ve `QApplication` gerektirir.
- `activate(plugin, api)`: eklentiyi, `requires` ile istediği yerleşik eklentilerden
  sonra, Studio'nun yaptığı gibi etkinleştirir ve `PluginManager` nesnesini döndürür;
  onun `deactivate(plugin.id)` metodu eklentinin kaydettiklerini geri alır. Tek başına
  `plugin.deactivate(api)` yalnızca eklentinin kendi temizliğini çalıştırır.
- `check_lifecycle(make_plugin, api, project=None)`: eklentiyi etkinleştirir, devre
  dışı bırakır ve yeniden etkinleştirir; eklentiden geriye bir kayıt kalırsa başarısız
  olur. Eklenti etkinken bir proje açmak için `project` verin.
- `check_imports_without_qt(modules)`: modülleri Qt'siz yeni bir Python sürecinde içe
  aktarır; Qt gerektirenlerin hata izleriyle başarısız olur.

Eklentiyi iki şekilde de test edin: Studio'nun betiklerde çalıştığı gibi `studio()`
ile ve `studio(ui=True)` ile. Şablonun `tests/conftest.py` dosyasındaki gibi
`SETUAV_STUDIO_DATA_DIR` değişkenini ayarlayıp her teste kendi Studio veri klasörünü
verin.

## Güvenlik {#security}

!!! danger "Eklentiler korumalı bir alanda çalışmaz"
    Eklentiler Setuav Studio süreci içinde, uygulamanın dosya, ağ ve işletim sistemi
    izinleriyle çalışır. Yalnızca güvendiğiniz yayımcıların eklentilerini kurun.
