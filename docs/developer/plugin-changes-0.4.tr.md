# 0.4'teki Eklenti Değişiklikleri

Setuav Studio 0.3 için yapılmış bir eklentinin 0.4'te çalışması için gereken
değişiklikler bunlardır. Arayüzün bugünkü halini [API Başvurusu](api.md) anlatır.

## Paket {#package}

- Eklenti, giriş noktası olan bir Python paketidir ve Eklenti Yöneticisi'nden kurulur.
  Eklenti arşivleri, kullanıcı eklenti klasörü ve `SETUAV_STUDIO_PLUGINS_DIR` kalktı.
  Üzerinde çalıştığınız eklentinin klasörünü Eklenti Yöneticisi'nde **Geliştirme
  Klasörleri** altına ekleyin.
- Çalıştığı Studio sürümlerini isteyin: `setuav-studio>=0.4,<0.5`. Studio başka bir
  sürüm için yapılmış eklentiyi etkinleştirmez.
- Eklenti devre dışı kalınca Studio onun kaydettiklerini geri alır. `unregister_*`
  metotları kalktı, `deactivate` isteğe bağlıdır.

`setuav-studio plugin new`, bütün bunlarla ve testlerle bir paket başlatır.

## Kullanıcı arayüzü {#user-interface}

`StudioAPI` Qt olmadan çalışır, böylece betikler de onu kullanabilir. Kullanıcı arayüzü
gerektirenler `api.ui` üzerindedir: önce `api.has_ui` değerine bakın ve Qt modüllerinizi
yalnızca o zaman içe aktarın.

| 0.3 | 0.4 |
|---|---|
| `api.register_panel`, `show_panel` | `api.ui.register_panel`, `show_panel` |
| `api.register_toolbar_item`, `refresh_toolbar_states` | `api.ui.register_toolbar_item`, `refresh_toolbar_states` |
| `api.register_tool`, `register_action` | `api.ui.register_tool`, `register_action` |
| `api.register_settings_page` | `api.ui.register_settings_page` |
| `api.register_component_editor`, `register_kind_editor`, `register_kind_icon` | aynıları `api.ui` üzerinde |
| `ComponentTypeContribution(editor=...)` | `api.ui.register_component_editor` |
| `api.viewport` | `api.ui.viewport` |
| `setuav_studio.api` içindeki `PanelContribution`, `SettingsPageContribution` | aynıları `setuav_studio.ui.api` içinde |
| `register_plugin_icons(id, folder)` | eklentinin `icons = "assets/icons"` özniteliği |
| `setuav_studio.ui.viewport` içindeki `SceneObject` | aynısı `setuav_studio.scene` içinde |

`api.register_scene_provider` ile Studio, bir sahne katmanını projeyle birlikte güncel
tutar; bunun için Qt gerekmez.

## Bileşenler {#components}

| 0.3 | 0.4 |
|---|---|
| `api.register_component_model` | `ComponentTypeContribution(model=...)` |
| `api.register_component_deriver` | `ComponentTypeContribution(derive=...)` |
| `api.register_component_icon` | `ComponentTypeContribution(icon=...)` |
| `BaseComponentEditor(parameter_fields=...)` | türün `model` sınıfının alanları |
| `bind_parametric_properties` | `bind_item_fields` |
| bileşenin `mirror` ve `symmetry` parametreleri | `mirror` değeri: `"XZ"`, `"XY"` veya `"YZ"`; `api.mirror_plane` ile okunur |
| bağlantı noktasının `available_when(target)` işlevi | `available_when(target, components)` |

- `Component` modeli bir bileşenin verisini sarar, değiştirmez. Bir bileşeni
  `api.set_field` ile değiştirin; bu, değeri denetler ve geri alınabilir.
- Bir bileşenin kopyasıyla `edit_component`, yalnızca `change` işlevinin kopyada
  değiştirdiklerini değiştirir.
- Alanın sınırları dışındaki bir değer sınıra çekilmez, reddedilir.

## Projeler {#projects}

| 0.3 | 0.4 |
|---|---|
| `api.register_project_upgrader` | `api.register_project_upgrades`, bir adım listesi |
| `ProjectDocument.kind`, `location` | `path`, her zaman bir `.suav` dosyası |
| `api.clear_progress`, `ProjectDocument.clear_solver_results`, `clear_solver_configs` | kalktı |

## Formüller {#formulas}

Bir değerin tek adı vardır, o da alanının adıdır: `main_wing.span`,
`main_wing.position_x`, `fuselage.segments[0].sections[1].width`. Studio kayıtlı
projelerin formüllerini yeniden yazar, eklentinin kodundakileri yazmaz.

## Arka plan görevleri {#background-tasks}

Görevler sıradan iş parçacıklarında çalışır. Geri çağrıları, Studio'nun kullanıcı arayüzü
varsa arayüz iş parçacığında, yoksa `api.tasks.wait_for_done()` içinde çalışır. Studio'nun
çekirdek nesneleri Qt sinyalleriyle değil, `setuav_studio.signal.Signal` ile haber verir.

## Yeni {#new}

- **Alanlar**: `component_fields`, `get_field` ve `set_field` her bileşen türünü aynı
  yolla okur ve yazar.
- **Kayıtlar**: `register_record_type`, eklentinin bir bileşen veya proje hakkındaki kendi
  verisini saklar.
- **İşlemler ve kataloglar**: `register_operation` ve `register_catalog`, eklentinin
  yapabildiklerini ve içinden seçilenleri betiklere açar.
- **Çıktılar**: `KIND = "output"` olan bir çözücü, projede saklanan dosyalar üretir.
- **Analizler**: bir çözücü `INPUTS` ile başka analizlerin sonuçlarını alır, neyin kuşkulu
  olduğunu `SolverResult.warnings` ile söyler ve `VERSION` ile önceki sonuçları eskitir.
- **Testler**: `setuav_studio.testing`, eklentinin etkinleşip kapanmasını ve içe
  aktardıklarını denetler.
- **Çeviriler**, 0.4.1'den beri: eklentinin `translations` özniteliği, metinlerinin başka
  dillerdeki hallerinin bulunduğu klasörü gösterir; bkz.
  [Çevirme](writing-a-plugin.md#translate-it).
