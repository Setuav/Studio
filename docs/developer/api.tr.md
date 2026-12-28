# API Başvurusu

Eklentiler dört modül kullanır:

- `setuav_studio.api`: `StudioAPI`, katkı tanımları ve `StudioPlugin`. Qt
  gerektirmez.
- `setuav_studio.ui.api`: `api.ui` ile ulaşılan `StudioUI`, `PanelContribution` ve
  `SettingsPageContribution` ile birlikte.
- `setuav_studio.scene`: `SceneObject`, temel şekilleri ve katmanları; bir eklentinin
  3B Görüntüleyici'ye verdiği sahne nesneleri. Qt gerektirmez.
- `setuav_studio.solver`: `AbstractSolver`, `SolverConfig` ve `SolverResult`; tablo,
  grafik ve özet türleri `setuav_studio.solver.results` içindedir.

Diğer modüller uygulamanın iç ayrıntılarıdır; bu kılavuzun onlardan içe aktardıkları
dışında her an değişebilir.

## StudioAPI

Bir bileşenin parametreleri, her bileşen türünde aynı şekilde, alanları üzerinden okunur
ve yazılır: `component_fields(component)` alanları listeler, `get_field` birini okur,
`set_field` bir değeri veya formülü geri alınabilir tek bir düzenleme olarak yazar. Bir
alanın `path` değeri, değerinin bileşenin parametrelerinde nerede olduğunu söyler
(`"geometry.planform.span"`); bir sayı, listenin içine girer
(`"geometry.segments.0.sections"`). Alanları türün `model` sınıfı, bir `Component`
sınıfı, bildirir; `fields_of(component)` bir bileşenin alanlarını o anki halleriyle,
değeri türeticinin hesapladığı yerlerde salt okunur olarak verir. Türün
`check(component, components)` fonksiyonu, birbiriyle bağdaşmayan parametreler için
`ValueError` fırlatır; örneğin borusundan küçük olmayan bir delik veya bölümleri
bağlandığı yere yerleştirilemeyen bir kanat. Bileşeni böyle bırakacak bir düzenleme
reddedilir (`ComponentTypeContribution.refusal`). Alanlar, bileşenin
`field.chosen(parameters)` ile okunan seçimlerini, bir şekli veya modu izler
(ayarlanmamışsa varsayılanı; olmayan veya okunamayan bir seçenekse None) ve
parametrelerini hiç denetlemez: türünün reddettiği, örneğin eski bir dosyadan gelen bir
bileşen, onu düzelten alanlarını korur ve denetimi, alan alan düzeltilmesine izin verir.
`field.read` ve `get_field`, eşleme veya liste olmayan bir şeyin ardındaki değer için,
örneğin alanların eşleme beklediği yerde metin varsa, `ValueError` fırlatır.
`unreadable(item)`, böyle saklanan ve alanlarıyla düzeltilemeyen bir bileşen veya kaydın
nedenini söyler: düzenleyicisinin yerinde bir ileti görünür, formüllere değer vermez,
türetilmez ve bunların her biri bildirilir; `set_field`, okunamayan bir şeyin içindeki
alanı reddeder. Düzenlemeler projenin kendi bileşenini veya kaydını, verilen öğenin (o
veya bir kopyası) kimliğiyle gösterdiğini değiştirir.
Değeri başka verilerden ölçülen bir alan, örneğin bir kanadın bölümlerinden gelen
açıklığı, `measure(item, components)` verir; değeri başka verileri de değiştiren bir
alan ise `set_field` metodunun aynı geri alma adımında çağırdığı
`apply(item, value, components)` fonksiyonunu verir. Bir formülün değeri, yazılan bir
değer gibi işlenir: hem ayarlanırken hem de her yeniden hesaplanışında alanın `check`,
`apply` ve bileşen türünün denetiminden geçer; bileşenlerde, kayıtlarda ve analizlerde
aynıdır. Formül, alanın `path` konumunda, `apply` fonksiyonunun orada bıraktığı değerin
yanında saklanır. Reddedilen bir değer öğeyi olduğu gibi bırakır ve bildirilir.
Formüller her düzenlemede yeniden hesaplanır; değiştirdikleri de o düzenlemenin geri
alma adımına girer. Yalnızca sayı alanları formül alır (`field.takes_formula`); tam
sayılı bir alanınki yuvarlanır. Formüller, düzenleyicilerin gösterdiği gibi formül
adlarıyla okunur ve yazılır (`field_formula`, `anchor_field_formula`, `parameters` ve
`set_field`, `set_anchor_field`, `set_parameter` metotlarının `formula` argümanı);
bileşen kimlikleriyle saklanır, böylece bir bileşen yeniden adlandırılınca geçerli
kalırlar. Bileşenleri formüllerdeki gibi adlandıran bir metin alanı, örneğin bir kısıtın
kuralı, `names_components` ayarlar ve aynı şekilde okunup yazılır. Bir tablo alanının
satırları `add_row`, `duplicate_row`, `move_row` ve `remove_row` ile, alanın `min_rows`
ve `max_rows` sınırları içinde düzenlenir; eklediği satırı `new_row(rows, index)`
fonksiyonu yapar. Satırını adlandıran bir metin sütunu, örneğin bir gövde segmentinin
etiketi, `unique` ayarlar: değeri boş olamaz ve diğer satırlarınkinden farklıdır;
çoğaltılan satırınki kopya olarak işaretlenir. Bir hücre de öğenin bir alanıdır; adı,
0'dan sayılan satırından ve sütunundan gelir ve `get_field`, `set_field`,
`field_formula` ile formüllerde aynıdır:
`set_field(fuselage, "segments[2].sections[0].width", 80.0)`. Bir sütunun
`measure(row, components)` ve `apply(row, value, components)` fonksiyonları satırı alır;
`row_fields(item, key, index)` bir satırın hücrelerini listeler,
`field.with_cells(item)` bir tabloyu ve ardından bütün hücrelerini verir. Bir tablonun
`row_columns(row)` fonksiyonu, bir satırın o anki sütunlarını verir; örneğin bir kesitin
profil türüne göre profil değerlerini. Bir satırın hücreleri satırdan fazlasına
bağlıysa, bir kanat bölümünün kök veterinin önceki bölümün uç veteri olması gibi, tablo
bunun yerine `item_cells(item, index)` verir: hücreler öğenin alanları olarak gelir.
Başka bir tablonun sütunu olan tablo da aynı şekilde adlandırılır:
`add_row(fuselage, "segments[2].sections")`, 3. segmente bir kesit ekler.
`ParameterField` ayrıca `exclusive_min`, `exclusive_max` ve `range_error(value)`
destekler. `set_field`; salt okunur bir alanı, sonlu olmayan sayıları, boş formülleri ve
alanın türü, sınırları veya seçenekleri dışındaki bir değeri reddeder. Değeri bir alanın
veya sütunun sınırları dışına çıkan formül saklanır ve ifade uyarısı olarak bildirilir;
alanının başka bir nedenle, örneğin seçenekleri arasında olmayan bir sayı olduğu için
reddettiği formül eski değerini korur ve hata olarak bildirilir.

Bir analiz başka analizlerin sonuçlarını alabilir: çözücüsünün `INPUTS` değeri girdi
adlarını çözücü kimliklerine eşler, `SolverConfig.inputs` onları veren analizleri
belirtir, çözücü de onları `self.inputs` içinde okur. `run_analysis`, analizi, son sonucu
eksik veya eski olanlardan sonra çalıştırır; her biri öncekini bekleyen bir görevdir.
Bir sonuç, hesaplandığından beri proje (`AbstractSolver.input_state(project)`;
varsayılan olarak bileşen renkleri dışındaki proje), yapılandırma, bir girdi veya
çözücünün `VERSION` değeri değiştiyse eskidir; bunu `fingerprint` değeri kaydeder. Bir
sürüm aynı girdilerden farklı sonuç hesaplıyorsa `VERSION` değerini artırın. Bir sonucun
kullanıcının sandığı şey olmasını engelleyen durumlar, cümleler halinde `warnings`
içine yazılır: Studio bir analizin son sonucununkileri **Sorunlar** içinde listeler.
Planlama hedeften başlar ve güncel bir girdiyi, onun kendi girdilerine bakmadan yeniden
kullanır. Başarısız olan bir adım, kendisinden sonrakileri atlatır
(`outcome="skipped"`).

`KIND` değeri `"output"` olan bir çözücü tasarımı incelemez, dosya üretir: STEP parçaları,
bir baskı projesi. Çalışmaları çıktı oluşturur; proje bunları dosyalarıyla birlikte
`.suav` dosyasında saklar. `run_output(steps, output_id=None, branch=False, name="")`
çıktı çözücülerini art arda çalıştırır: `output_id` yoksa, adı `name` veya ilk adımın
`LABEL` değeri olan (ad doluysa numara alan) yeni bir çıktıya; varsa o çıktıdaki aynı
adımların ve onlarınkini alanların sonuçlarının yerine; `branch` ile de adımların aldığı
sonuçları paylaşan yeni bir çıktıya. Bir adım `INPUTS` girdilerini kendisinden önceki
adımlardan veya çıktıdan alır. Dosyalarını `self.directory` içine yazar ve saklanacak
olanları sonucunda belirtir: kullanıcıya sunulan `artifacts` (etiketten yola) ve yalnızca
onu alan adımların okuduğu yollar olan `data_files`. Bunlar adım biter bitmez proje
dosyasına, adsız bir projede ilk kaydedişte girer. Girdilerinin dosyalarını
`self.input_directories` içinde okur. `outputs()` çıktıları, `output_results(output_id)`
sonuçlarını listeler; `output_folder(result_id)` bir sonucun dosyalarının okunduğu
yerdir; `save_output_file(result_id, artifact, destination)` birini, çözücüsünün
`save_artifact` metodunun yaptığı gibi kaydeder: çözücü onu değiştirmedikçe bir kopyadır.
`rename_output` geri alınabilir; `remove_output` alınamaz ve kaydetme, silinen çıktının
dosyalarını dosyadan çıkarır. `remove_output_result(output_id, result_id)` bir sonucu ve
ondan yapılanları (`output_results_from` listeler), sonuncusuyla birlikte çıktıyı da
siler. `cancel_output(output_id)` onun için çalışan çözücüleri durdurur. Çıktı çözücüsü
analiz oluşturmaz: `add_analysis` onu reddeder ve eski bir projedeki böyle bir analiz,
proje açılınca kaldırılır.

Kayıt, bir eklentinin bir bileşen (`target`) veya proje hakkındaki verisidir: bir
kanattaki menteşe, bir projenin baskı toleransları. Kayıt türü kimlikleri
`<plugin id>:<name>` biçiminde olmalı, ad boş olmamalı ve `:` içermemelidir. Kayıt bir
bileşen değildir: yeri, kütlesi veya bağlantıları yoktur, yalnızca parametreleri vardır.
Bunlar bir bileşeninkiler gibi alanlarıyla okunup yazılır ve formüllerde kimliğiyle
anılır; kimlik, bileşeninkinden ve türünün sonundan oluşur (`main_wing_hinge`) ya da
`add_record(..., id=...)` ile önerilir ve formül adlarında çakışmayacak biçime getirilir.
Hem menüler hem betikler için kayıt eklemenin tek yolu `add_record` metodudur:
başlangıç parametrelerini (`new_parameters`) ve şu an neden bir bileşene
eklenemeyeceğini (`cannot_add`) türü verir; `cannot_add_record` bunu menüye söyler.
Studio bir kaydı hedefiyle birlikte siler, bileşen başvuruları (`component_type` olan
alanlar) bozuk olanı bildirir ve eklentiyi projenin gerektirdiği eklentiler arasına
yazar. Kayıtları ağaçta gösteren ve çizen eklentidir. Proje geneline ait bir türün,
`single` olmadıkça istediği kadar kaydı olabilir. `rename_record(record_id, name)` birini
adlandırır; boş ad veya aynı türden başka bir kaydın adı reddedilir. Studio'nun kendi
tasarım kısıtları `org.setuav.core:constraint` türünde kayıtlardır; alanları
`expression`, `severity`, `enabled` ve `description` alanlarıdır.

Bir eklentinin `activate` metodu çalışırken kaydettiklerini, eklenti devre dışı kalınca
Studio kaldırır; bu yüzden `unregister_*` metotları yoktur. Bkz.
[Temizlik](index.md#cleanup).

| Alan | `StudioAPI` üyeleri | Tanım |
|---|---|---|
| Bileşenler | `register_component_type` (`model`, `icon`, `derive`, `check` ve `create` dahil), `component_types`, `add_component`, `component_fields`, `fields`, `transform_fields`, `mirror_fields`, `mirror_plane`, `mass_fields`, `envelope_fields`, `get_field`, `set_field`, `field_formula`, `rename_component` | `ComponentTypeContribution`, `ComponentDeriver`, `ParameterField` |
| Yerleşim | `attach_targets`, `attach_component`, `component_anchors`, `component_anchor`, `anchor_fields`, `set_component_anchor`, `set_anchor_field`, `anchor_field_formula`, `place_component` | `AttachmentAnchorContribution` (`available_when(target, components)` dahil) |
| Proje ağacı | `register_project_tree_provider`, `register_component_tree_provider`, `register_component_menu_provider` | `ProjectTreeNodeContribution`, `ComponentTreeNodeContribution`, `ComponentMenuItemContribution` |
| 3B sahne | `register_scene_provider` | `SceneContribution`, `SceneObject` |
| Kayıtlar | `register_record_type`, `get_record_type`, `record_types`, `records`, `cannot_add_record`, `add_record`, `rename_record`, `remove_record`, `record_fields` | `RecordTypeContribution` |
| Analizler | `register_solver`, `solver_ids`, `add_analysis`, `add_plot`, `set_plot`, `add_plot_series`, `set_plot_series`, `remove_plot_series`, `reset_plot`, `remove_plot`, `analysis_fields`, `rename_analysis`, `set_analysis_inputs`, `add_solver_config`, `run_analysis`, `cancel_analysis`, `running_analyses`, `run_solver`, `get_solver_results` | `AbstractSolver`, `SolverConfig`, `SolverResult` |
| Çıktılar | `run_output`, `cancel_output`, `running_outputs`, `outputs`, `output_results`, `output_folder`, `save_output_file`, `rename_output`, `remove_output`, `output_results_from`, `remove_output_result` | `AbstractSolver` (`KIND = "output"`), `SolverResult.artifacts` |
| Proje verisi | `project`, `edit_component`, `edit_project`, `transaction`, `undo`, `redo`, `register_project_upgrades` | `ProjectUpgradeStep` |
| Parametreler | `parameters`, `add_parameter`, `set_parameter`, `set_parameter_quantity`, `rename_parameter`, `remove_parameter` | — |
| İşlemler | `register_operation`, `operations`, `get_operation`, `register_catalog`, `catalogs` | `OperationContribution`, `CatalogContribution` |
| Görünüm | `component_color`, `set_component_color` | — |
| Olaylar | `subscribe`, `publish`, `on_project_changed`, `on_selection_changed`, `set_selection` | `StudioEvents` (`PROBLEMS_CHANGED` dahil) |
| Bildirim | `show_status`, `report_progress`, `set_problems`, `clear_problems`, `tasks.submit` (`after`, `on_skipped`, `TaskStatus.SKIPPED`) | `Problem` (isteğe bağlı `target`) |

Bir bileşen türünün `create(project, target)` fonksiyonu, yeni bir bileşenin olduğu gibi
geçerli verisini döndürür; `add_component(type_id, attach_to=None, name=None)` onu araç
çubuğunun yaptığı gibi ekler, ona ad ve kimlik verir. Araç çubuğu, işlemler ve betikler
bileşenleri hep böyle ekler; bu yüzden yeni bir bileşenin içeriği bir araç çubuğu geri
çağrısında değil, türünde durur.
`fields(item)` bir bileşenin, kaydın veya analizin bütün alanlarını listeler. Bir
bileşende önce türünün alanları, sonra bulunduğu yeri veren `transform_fields(component)`
gelir. Bunlar Studio'nun kendi alanlarıdır: mm olarak `position_x`/`_y`/`_z`, bir
bağlantı noktası yerleştiriyorsa salt okunurdur ve o zaman yeri mm olarak
`offset_x`/`_y`/`_z` belirler; derece olarak da `rotation_roll`/`_pitch`/`_yaw`. Sonra
`mirror_fields(component)` gelir: `mirror`, tek bileşen için `""` veya simetriğinin
alındığı araç düzlemi `"XZ"`, `"XY"` ya da `"YZ"`; türü
`ComponentTypeContribution.mirrors` ayarlıyorsa sunulur, bağlandığı şeyle birlikte
simetriği alınıyorsa salt okunurdur. `mirror_plane(component)` simetriğinin alındığı
düzlemi, kendisininkini veya devraldığını, ya da None verir. Sonra
`mass_fields(component)` gelir: g olarak `mass`, türü türetiyorsa salt okunur; mm olarak
`cg_x`/`_y`/`_z` ve kg·m² olarak `inertia_ixx` … `inertia_iyz`, ayarlanana kadar zarfı
izler. En son `envelope_fields(component)` gelir: `envelope_shape`, `envelope_axis`,
`envelope_size_x` … ve `envelope_offset_x` …; mm olarak, yalnızca sayıdır ve zarf
geometriden geliyorsa salt okunurdur; türü `derived_envelope` ile türetiyorsa şekli ve
boyutu da öyledir. Türü `parameters_only` olan bir parçada, örneğin uç kapağında,
yalnızca türünün alanları ve `mirror` vardır: üzerinde olduğu bileşenle birlikte durur ve
tartılır. Değeri parametrelerinde değil bileşenin kendisinde saklanan bir alan
`in_parameters=False` ayarlar; `path` değeri o zaman bileşenden başlar.

`rename_component(component_id, name)` bir bileşeni adlandırır; boş ad veya başka bir
bileşenin adı (`NameTakenError`) reddedilir. Aynı şekilde `add_analysis(solver_id)`,
`default_parameters(project)` değerleriyle bir analiz ekler: `component_type` değeri olup
varsayılanı olmayan alan, projenin o türdeki ilk bileşenini gösterir. Bir analizin
parametreleri de alandır: `analysis_fields(config)` çözücüsünün alanlarını listeler;
`get_field`, `set_field` ve `field_formula`, bileşen gibi `SolverConfig` de alır.
`SolverConfig`, analizini `config_id` ile gösterir: bu metotlar, geri almadan sonra da
projenin onun için sakladığını okur ve değiştirir; kendi `parameters` değeri ise okunduğu
gibi kalır (`get_solver_config` onları yeniden okur). Gerisini
`rename_analysis(config_id, name)` ve `set_analysis_inputs(config_id, inputs)` ayarlar;
başka bir analizin adı, bir `ValueError` olan `NameTakenError` fırlatır.
Bir sonucun grafikleri `add_plot`, `set_plot` (başlık, x sütunu), `add_plot_series`,
`set_plot_series` (sütun, etiket, renk, biçem), `remove_plot_series`, `reset_plot` ve
`remove_plot` ile düzenlenir; her biri, sonucun yeni bir kopyasını saklayan bir geri alma
adımıdır.

`transaction(description)`, içinde yapılan düzenlemeleri ya hep ya hiç tek bir geri alma
adımında toplar: blok hata fırlatırsa düzenlemeleri geri alınır ve hata iletilir. Geri
alma dışında tutulan değişiklikler, örneğin analiz sonuçları, kalır.

`register_project_upgrades(self.id, steps)`, bir sürüm eklentinizin verisini saklama
biçimini değiştirdiğinde projelerin açılmaya devam etmesini sağlar. 1. adım sürüm 0'ın
verisini sürüm 1'e, 2. adım sürüm 1'i 2'ye çevirir ve böyle sürer; adım sayısı yazdığınız
sürümdür. Studio, bir proje açılırken onun geride kaldığı adımları çalıştırır.

```python
def latch_to_table(data: dict[str, Any]) -> bool:
    """Version 1: a cover's `latch_type` is its `latch` table's `type`."""
    changed = False
    for record in data.get("records", []):
        parameters = record.get("parameters", {})
        if record["type"] == "com.acme.tools:cover" and "latch_type" in parameters:
            parameters["latch"] = {"type": parameters.pop("latch_type")}
            changed = True
    return changed


api.register_project_upgrades(self.id, [latch_to_table])
```

Bir alan yeniden adlandırılınca, kaldırılınca veya değeri başka bir anlama gelmeye
başlayınca adım ekleyin; yeni bir alan adım gerektirmez. Yayımlanmış bir adımı asla
değiştirmeyin. Adımı olmayan bir eklenti hiçbir şey kaydetmez ve projeleri sürüm 0'dadır.

### İşlemler {#operations}

İşlem, Studio'nun yapabildiği bir şeydir; betikler, düzenleyiciler ve eklentiler için bir
kez yazılır. `<group>.<verb>` kimlikli (`field.set`) bir `OperationContribution` olup bir
başlığı, bir açıklaması, `ParameterField` olarak girdileri (`optional` olmayan girdi
zorunludur; None verilen isteğe bağlı girdi varsayılanını alır), projeyi değiştirip
değiştirmediği (`mutates`) ve işi yapıp JSON'a uygun veri döndüren
`run(session, inputs)` fonksiyonu vardır. Studio'nun grupları (`project`, `types`,
`component`, `field`, `row`, `record`, `constant`, `analysis`, `output`, `catalog`)
kendisinindir; bir eklenti işlemlerini kendi grubunda adlandırır. Betikler onları
fonksiyon olarak kullanır: `from setuav_studio.operations import acme`,
`acme.fit_covers(project)`. `makes_output` ayarlayan bir işlem, çözücülerini onların
bitmesini bekleyen `session.run_output(steps, name=...)` ile çalıştırır ve `output.get`
ne veriyorsa onu döndürür; betik ise çıktının kendisini alır.

`CatalogContribution`, betiklere seçilecek şeyler verir; örneğin debug eklentisinin
işaretleri: `from setuav_studio.catalog import markers`;
`project.crate_flag.preset = markers.red_small` da kataloğun `pick` işlemini çalıştırır.
Motorlar gibi büyük bir katalog `named` değildir: girdileri `motors.search("2216")` ile
bulunur ve ancak o zaman okunur. `fields` ve `values` bir girdiden ne okunacağını
(`motor.kv`), `sets` ise alan olmayan yerde neye atanacağını (`propulsor.motor`) söyler.
`pick` yoksa girdinin kimliği, atandığı alanın değeridir; örneğin bir kanat profilinin
adı. `catalog.search` aynı aramanın işlem halidir.

`setuav_studio.operations.Session` işlemleri çalıştırır: `Session.headless()`,
Studio'nun yükleyeceği eklentilerle veya yalnızca `plugins=[...]` ile belirtilenlerle
kendi Studio'sunu açar; `Session(api)` çalışan bir Studio üzerinde çalışır.
`run(id, **inputs)` girdileri denetler, açık ve yazılabilir bir proje yokken değişikliği
reddeder ve değişikliği, başarısız olursa bütünüyle geri alınan tek bir geri alma adımı
olarak çalıştırır; `transaction(title)` işlemleri aynı şekilde gruplar.
`session.on_progress` ayarlıysa, çalışanın adı ve onun `TaskProgress` değeriyle çağrılır.
`session.names` her şeyi formüllerdeki gibi adlandırır: bir bileşeni formül adıyla
(`main_wing`), bir kaydı kısa çizgileri alt çizgi yapılmış kimliğiyle, herhangi bir şeyi
`#<id>` biçiminde saklanan kimliğiyle ve bir alanı `<name>.<field>` olarak.
Bir düzenleyici de işlemi aynı şekilde, Studio'sunun api'siyle kurulan `Session(api)` ile
çalıştırır; taşıyıcı yüzey düzenleyicisinin bir bölümü ikiye ayırması gibi.
Düzenleyiciler proje verisini yalnızca alanlar, satırlar, işlemler ve API'nin kendi
metotlarıyla değiştirir; `edit_project`, `edit_component` veya extension düzenlemeleriyle
asla. Böylece bir betik onu aynı kurallarla değiştirir. Extension alanları eklentinin
türettiğini saklar; kullanıcının ayarladığı şey bir alandır.

Kendisinden isteneni yapamayan bir işlem `OperationError(code, message, **details)`
fırlatır; kodu `setuav_studio.operations.CODES` içindendir (`not_found`,
`invalid_value`, `read_only`, `conflict`, `no_project`, `cancelled`, `failed`).
Belgelenmiş hataları çağıranın yanlışı olan API çağrılarını `api_errors()` içine alın; o,
`KeyError` ve `ValueError` hatalarını `not_found` ve `invalid_value` yapar. Diğer her hata
bir yazılım hatası olarak iletilir.

Studio'nun her `StudioAPI` üzerindeki kendi işlemleri şunlardır; değerler alanın
biriminde düz sayılardır, formüller düzenleyicilerin gösterdiği gibi yazılır:

| Grup | İşlemler |
|---|---|
| `project` | `new`, `open`, `save`, `info`, `validate`, `undo`, `redo` |
| `types` | `list` (bileşen, kayıt ve analiz türleri), `get` (bir türün alanları) |
| `component` | `list`, `get`, `add`, `remove`, `attach`, `place`, `update` |
| `field` | `list`, `get`, `set` |
| `row` | `add`, `remove` (bir bileşenin tablosunun satırları; örneğin bir kanadın bölümleri) |
| `catalog` | `search` |
| `record` | `list`, `add`, `rename`, `remove` |
| `constant` | `list`, `set`, `remove` |
| `analysis` | `list`, `get`, `add`, `set`, `run` (zinciri bekler ve `timeout` dolunca durdurur), `results`, `remove` |
| `output` | `list`, `get`, `save_files`, `remove` |

```python
from setuav_studio.operations import Session

session = Session.headless()
session.run("project.open", path="talon.suav")
session.run("field.set", field="main_wing.span", value=950)
ran = session.run("analysis.run", analysis="Alpha Sweep", timeout=120)
print(ran["result"]["summary"])
```

## StudioUI

Studio, betiklerden ve testlerden kullanıcı arayüzü olmadan da çalışır. Bir eklenti
modellerini, türeticilerini, çözücülerini ve sahne sağlayıcılarını her zaman `StudioAPI`
üzerine, panellerini, düzenleyicilerini ve araç çubuğu öğelerini ise yalnızca `api.has_ui`
doğruyken `api.ui` üzerine kaydeder; aksi halde `api.ui`, `RuntimeError` fırlatır.
Eklentinin Qt modüllerini bu dalın içinde içe aktarın; böylece eklenti Qt olmadan
yüklenir.

| Alan | `api.ui` üyeleri | Tanım |
|---|---|---|
| Paneller | `register_panel`, `show_panel` | `PanelContribution` |
| Araç çubuğu | `register_toolbar_item`, `refresh_toolbar_states` | `ToolbarContribution`, `ToolbarMenuItemContribution` |
| Menüler | `register_tool` (Araçlar menüsü), `register_action` (herhangi bir menü yolu) | `ToolContribution`, `ActionContribution` |
| Ayarlar | `register_settings_page` | `SettingsPageContribution` |
| Düzenleyiciler | `register_component_editor`, `register_kind_editor` | — |
| İkonlar | `register_kind_icon`; bir bileşen türünün ikonu, katkısının `icon` değeridir | — |
| 3B Görüntüleyici | `viewport` | — |

Sayısal düzenleyici alanları `ParameterField` ve `TableParameterField` ile tanımlanır; bir
alan sayı veya proje sabitlerini kullanan bir formül tutabilir. Bir alanın `decimals`
değeri, saklandığı birimdeki hassasiyetidir ve değerle birlikte gösterim birimine
çevrilir: g olarak bir ondalık basamak, kg olarak dört basamak gösterir. Saklanan bir
değeri düzenleyici alanı dışında göstermek için `setuav_studio.units` modülünden
`get_unit_manager().format_value(value, quantity, decimals)`, yalnızca sayı için
`format_number` kullanın. `component_type` değeri olan bir alan, projenin o türdeki
bileşenlerini adlarıyla listeler ve seçilen bileşenin kimliğini saklar.

!!! warning "Arayüzü bekletmeyin"
    Uzun işleri `api.tasks.submit` üzerinden çalıştırın; böylece Qt arayüzünün iş
    parçacığı hiç bloke olmaz. Studio'nun çalıştırdığı bir çözücü zaten arka planda
    çalışır.

## Analizler {#analyses}

Bir analiz, bir çözücü sınıfı ile projeye bir yapılandırma ekleyen bir araç çubuğu
öğesidir. Çözücü, düzenlenebilir parametrelerini `PARAMETER_FIELDS` içinde bildirir ve
özet değerleri, tablolar ve grafikler içeren bir `SolverResult` döndürür:

```python
from typing import ClassVar

from setuav_studio.api import ParameterField
from setuav_studio.solver import AbstractSolver, SolverResult


class HoverSolver(AbstractSolver):
    PARAMETER_FIELDS: ClassVar[list[ParameterField]] = [
        ParameterField(key="altitude", label="Altitude", unit="m", quantity="altitude"),
    ]

    def run(self) -> SolverResult:
        return SolverResult(solver_id="com.example.hover", config=self.config, name="Hover")
```

Eksiksiz bir çözücü için bkz. [Eklenti Yazma](writing-a-plugin.md). Onu `activate`
içinde `api.register_solver("com.example.hover", HoverSolver, icon="...")` ile kaydedin.
İkon, Proje Gezgini'nde çözücünün analizlerinin yanında görünür. Bir çıktı, ilk adımının
ikonunu veya o adımın kaydedildiği `output_icon` değerini alır.
`"analysis"` grubuna, geri çağrısı çözücü için bir `SolverConfig` ile
`api.add_solver_config` çağıran bir araç çubuğu öğesi ekleyin.

## Bileşen renkleri {#component-colors}

Her bileşenin rengi projenin parçasıdır (`"color": "#RRGGBB"`). Rengi yoksa türü
`subpart` olan bir bileşen bağlandığı bileşenin rengini alır, diğerleri gridir;
`component_color` bu kurala göre yanıt verir. 3B Görüntüleyici, bir bileşeni çizen her
sahne nesnesinin yüzeylerini o renge boyar. Bu yüzden bir eklenti sahne nesnelerini doğru
`component_id` ile kurar ve bileşen geometrisi için renk seçmez. Halkalar, çizgiler ve üst
katmanlar, işaretler ve başka görsel yardımcılar için kendi renklerini korur.

## İkonlar {#icons}

Bir `icon` alanı ikon adı veya dosya yolu alır; `api.ui` ikon kayıtları `QIcon` da alır.
Adlar şu sırayla aranır: eklentilerin kaydettiği ikonlar,
`src/setuav_studio/assets/icons/` içindeki çekirdek ikonları, ardından
`src/setuav_studio/assets/icons/carbon/` içindeki IBM Carbon ikonları; bunlar
`chart--line` gibi Carbon adlarıyla bulunur. Carbon ikonları temanın metin rengiyle
çizilir.

Kendi ikonlarınızı eklemek için eklentinin bir klasörüne, ikonun adını taşıyan birer SVG
koyun ve klasörü, eklentiyi tanımlayan modüle göre belirtin:

```python
class Plugin:
    id = "com.acme.hover"
    icons = "assets/icons"
```

Böylece `assets/icons/hover.svg`, `hover` ikonu olur. Kullanıcı arayüzü varsa Studio
ikonları `activate` çalışmadan önce kaydeder, böylece eklentinin kaydettiği her şey onları
kullanabilir; eklenti devre dışı kalınca da kaldırır. Yerleşik ikonların izometrik
biçemini `src/setuav_studio/assets/icons/tools/iso.py` üretir.
