# Eklenti Yazma

Bu sayfa küçük ama eksiksiz bir eklenti hazırlar: **Hover Power**. Eklenti, bir rotor
çapı aralığı için uçağın ideal askıda kalma gücünü kestiren bir analizi tablosu,
grafiği ve özetiyle ekler. Bunu yaparken çoğu eklentinin gerektirdiği parçaları
kullanır: parametreli bir çözücü, bir araç çubuğu öğesi ve projenin verisi.

## Projeyi başlatma {#start-the-project}

`setuav-studio plugin new`, testleriyle birlikte bir eklenti projesi yazar; klasörün
adı paket adı olur:

```console
setuav-studio plugin new hover-power --id com.example.hover
```

```text
hover-power/
├── pyproject.toml
├── README.md
├── src/
│   └── hover_power/
│       ├── __init__.py
│       └── plugin.py
└── tests/
    ├── conftest.py
    └── test_plugin.py
```

`pyproject.toml`, eklentiyi `setuav_studio.plugins` giriş noktası grubunda bildirir;
böylece Studio, paket kurulunca onu bulur. Çalıştığı Studio sürümleri de buradadır:

```toml
[project]
name = "hover-power"
version = "0.1.0"
dependencies = ["setuav-studio>=0.4,<0.5"]

[project.entry-points."setuav_studio.plugins"]
"com.example.hover" = "hover_power.plugin:Plugin"
```

Aşağıdaki sınıf için giriş noktasını `hover_power.plugin:HoverPowerPlugin` yapın ve
`src/hover_power/solver.py` dosyasını ekleyin.

## Çözücü {#the-solver}

Bir çözücü parametrelerini `ParameterField` olarak bildirir ve `SolverResult`
döndürür. Studio, parametre düzenleyicisini bu alanlardan kurar, çalıştırmadan önce
aralıklarını denetler ve çözücüyü arka planda, `self.project` açık proje olacak şekilde
çalıştırır.

Sonuçta tablolar, bir tablonun sütunlarını çizen grafikler ve özet satırları vardır.
Studio'nun kullanıcının gösterim birimleriyle gösterebilmesi için her sütuna ve özet
satırına birimini verin.

`LABEL`, analiz türünün düzenleyicisindeki adıdır. Parametre veya özet satırı çoksa her
`ParameterField` alanına bir `group` verin, özet anahtarlarını `SUMMARY_GROUPS` içinde
gruplara ayırın ve özeti `grouped_summary(items)` ile kurun; düzenleyici her grup için
başlıklı bir tablo gösterir.

```python title="src/hover_power/solver.py"
"""Ideal hover power of the aircraft for a range of rotor diameters."""

from __future__ import annotations

import math
from typing import ClassVar

from setuav_studio.api import ParameterField
from setuav_studio.project import ProjectDocument
from setuav_studio.solver import AbstractSolver, SolverResult
from setuav_studio.solver.results import (
    PlotDefinition,
    PlotSeriesDef,
    SummaryItem,
    TableColumn,
    TableDefinition,
)

SOLVER_ID = "com.example.hover:hover-power"
STANDARD_GRAVITY = 9.80665


class HoverPowerSolver(AbstractSolver):
    """Momentum-theory hover power for rotor diameters from Diameter Min to Max."""

    PARAMETER_FIELDS: ClassVar[list[ParameterField]] = [
        ParameterField(
            key="rotor_count",
            label="Rotors",
            field_type=int,
            default=4,
            min_value=1,
            max_value=12,
            decimals=0,
        ),
        ParameterField(
            key="diameter_min",
            label="Diameter Min",
            unit="mm",
            quantity="length",
            default=200.0,
            min_value=10.0,
            max_value=5000.0,
        ),
        ParameterField(
            key="diameter_max",
            label="Diameter Max",
            unit="mm",
            quantity="length",
            default=500.0,
            min_value=10.0,
            max_value=5000.0,
        ),
        ParameterField(
            key="air_density",
            label="Air Density",
            unit="kg/m³",
            default=1.225,
            min_value=0.1,
            max_value=2.0,
            decimals=3,
        ),
    ]

    @classmethod
    def unmet_requirement(cls, project: ProjectDocument) -> str | None:
        if project.mass_properties.mass_kg <= 0.0:
            return "Give the components a mass first."
        return None

    def run(self) -> SolverResult:
        parameters = self.config.parameters
        rotors = int(parameters["rotor_count"])
        density = float(parameters["air_density"])
        low, high = float(parameters["diameter_min"]), float(parameters["diameter_max"])
        # The project's total mass, in kg, from every component's mass.
        weight_n = self.project.mass_properties.mass_kg * STANDARD_GRAVITY
        thrust_n = weight_n / rotors

        diameters_mm = [low + (high - low) * i / 9 for i in range(10)]
        powers_w = []
        for diameter_mm in diameters_mm:
            disk_area_m2 = math.pi * (diameter_mm / 2000.0) ** 2
            powers_w.append(rotors * thrust_n**1.5 / math.sqrt(2.0 * density * disk_area_m2))

        table = TableDefinition(
            id="hover",
            title="Hover",
            columns=[
                TableColumn("diameter", "Rotor Diameter", "mm", "length"),
                TableColumn("power", "Ideal Power", "W", "power"),
            ],
            data={"diameter": diameters_mm, "power": powers_w},
        )
        plot = PlotDefinition(
            id="power",
            title="Power",
            table_id="hover",
            x_column="diameter",
            series=[PlotSeriesDef("power", "Ideal Power")],
            x_label="Rotor Diameter",
            y_label="Ideal Power",
        )
        return SolverResult(
            solver_id=SOLVER_ID,
            config=self.config,
            name=self.config.name,
            summary={
                "thrust": SummaryItem("thrust", round(thrust_n, 2), "Thrust per Rotor", "N"),
                "power": SummaryItem("power", round(powers_w[-1], 1), "Power at Max Diameter", "W"),
            },
            tables={table.id: table},
            plots={plot.id: plot},
        )
```

!!! tip "İpucu"
    Modeli proje üzerinden okuyun: `self.project.mass_properties` toplam kütleyi ve
    CG'yi, `self.project.data["components"]` bileşenleri, `self.project.get_scope()` ise
    formüllerin gördüğü değerleri verir.

`unmet_requirement`, tasarımda analiz için neyin eksik olduğunu bir cümleyle söyler;
analiz çalışabiliyorsa `None` döndürür. Bir neden döndürdüğü sürece araç çubuğu öğesi
kapalıdır; Studio analizi başlatmaz ve nedeni durum çubuğunda gösterir.

## Eklenti {#the-plugin}

Eklenti, çözücüyü ve Studio'nun kullanıcı arayüzü varsa **analysis** grubunda bir araç
çubuğu öğesini kaydeder. Araç çubuğu öğesi projeye çözücünün bir yapılandırmasını
ekler; bu, varsayılan parametreleriyle **Analizler** altında görünür. Eklenti devre
dışı bırakılınca Studio, `activate` metodunun kaydettiklerini geri alır; bu yüzden
eklentiye `deactivate` gerekmez.

```python title="src/hover_power/plugin.py"
"""Hover Power: an example Setuav Studio plugin that adds an analysis."""

from __future__ import annotations

from setuav_studio.api import StudioAPI, ToolbarContribution
from setuav_studio.solver import SolverConfig
from setuav_studio.solver.launch import analysis_available

from .solver import SOLVER_ID, HoverPowerSolver

TOOLBAR_ID = "com.example.hover.add-analysis"


class HoverPowerPlugin:
    id = "com.example.hover"

    def activate(self, api: StudioAPI) -> None:
        api.register_solver(SOLVER_ID, HoverPowerSolver, icon="chart--line")
        if api.has_ui:
            api.ui.register_toolbar_item(
                ToolbarContribution(
                    id=TOOLBAR_ID,
                    title="Add Hover Power Analysis",
                    icon="chart--line",
                    callback=lambda: self._add_analysis(api),
                    enabled_when=lambda: analysis_available(api, HoverPowerSolver),
                    group="analysis",
                    order=280,
                )
            )

    @staticmethod
    def _add_analysis(api: StudioAPI) -> None:
        api.add_solver_config(
            SolverConfig(
                solver_id=SOLVER_ID,
                name="Hover Power",
                parameters=HoverPowerSolver.default_parameters(),
            )
        )
```

## Deneme {#try-it}

**Araçlar → Eklenti Yöneticisi**'ni açın, `hover-power` klasörünü **Geliştirme
Klasörleri** altına ekleyin; Studio eklentiyi kurmadan `src/` içinden yükler. Bir proje
açın, araç çubuğunda **Add Hover Power Analysis** düğmesine tıklayın ve analizi
çalıştırın. **Hover** tablosu ve **Power** grafiği analizin altında görünür; özet, rotor
başına itkiyi gösterir.

## Test etme {#test-it}

Projenin testleri eklentinin etkinleştiğini, geride kayıt bırakmadan devre dışı
kaldığını ve çekirdeğinin Qt olmadan içe aktarıldığını denetler; bkz.
[Eklentiyi test etme](index.md#testing-a-plugin). Testleri bir Setuav Studio kaynak
kopyasının Python ortamıyla çalıştırın:

```console
uv run --project path/to/setuav-studio pytest
```

Çalışınca [paketleyip yayımlayın](publishing.md).

## Çevirme {#translate-it}

Eklentinin sınıfında çevirilerinin klasörünü belirtin:

```python
class HoverPowerPlugin:
    id = "com.example.hover"
    translations = "translations"
```

Eklentinin Studio'ya verdiği adlar, örneğin bir `ParameterField` alanının `label`
değeri veya bir tablonun `title` değeri, kodda düz İngilizce kalır: Studio onları
kullanıcının dilinde gösterir. Kendi arayüz öğelerinizde her metni, her Qt programında
olduğu gibi `self.tr("Rotor")` biçiminde yazın. Sonra projenin klasöründe bir dilin,
örneğin Türkçe için `tr`, metinlerini toplayın:

```console
uv run --project path/to/setuav-studio setuav-studio plugin translate tr
```

Komut, metinleri `src/hover_power/translations/tr.ts` dosyasında listeler. Orada Qt
Linguist veya bir metin düzenleyiciyle çevirin ve komutu yeniden çalıştırın: Studio'nun
okuduğu `tr.qm` dosyasını derler ve çevrilecek kaç metin kaldığını söyler. Kod
değişince komutu bir kez daha çalıştırın; yeni ve değişen metinler işaretlenir. İki
dosyayı da pakette tutun.

- Bir ad, metin olarak yazıldığı yerde bulunur: çağrının içinde, büyük harfli bir
  sabitte veya onu ileten bir fonksiyonun çağrısında. `f"Rotor {number}"` gibi kodla
  birleştirilen bir ad bulunmaz.
- Bir f-string içindeki `self.tr(...)` de bulunmaz; metni önce bir değişkene alın.
- "Mass" gibi Studio'nun da kullandığı adları Studio çevirir; bunlar listelenmez.
- Sayı içeren bir metnin, `self.tr("%n rotor(s)", "", count)`, İngilizcede tekil ve çoğul
  biçimleri gerekir: komutu `en` için de çalıştırın.
- Çekirdekten gelen bir adı gösteren kendi etiketiniz, onu
  `setuav_studio.ui.language.shown(name, "com.example.hover")` ile alır; böyle bir eklenti
  `setuav-studio>=0.4.1,<0.5` ister. Studio 0.4.0 diğer eklentileri İngilizce gösterir.
- Projeye çevrilmiş metin yazmayın ve bir bileşeni çevrilmiş metinle aramayın: proje her
  dilde aynıdır.

## Sonraki adımlar {#next-steps}

- `api.ui.register_panel` ve bir `PanelContribution` ile panel ya da
  `api.ui.register_tool` ile Araçlar menüsüne komut ekleyin; bkz.
  [StudioUI](api.md#studioui).
- Klasörünü eklentinin `icons` değerinde belirterek kendi ikonlarınızı ekleyin; bkz.
  [İkonlar](api.md#icons).
- `register_component_type` ile bir bileşen türü, `api.ui.register_component_editor` ile
  düzenleyicisini ekleyin ve onu `register_scene_provider` ile çizin: projeden
  eklentinin katmanındaki sahne nesnelerini üreten, Studio'nun güncel tuttuğu bir
  fonksiyon. 3B Görüntüleyici onları bileşenin rengiyle boyar; bkz.
  [Bileşen renkleri](api.md#component-colors). Studio fonksiyonu her düzenlemeden sonra
  çağırır: bir bileşenden şekil kuran fonksiyonu, `setuav_studio.scene.kept`
  modülündeki `@kept_shape("id", "parameters")` ile işaretleyip bileşenin hangi
  alanlarını okuduğunu belirtin; yalnızca bunlardan biri değişince yeniden çalışır.
- Eklentinin projede sakladığı veriyi kayıtlar olarak (`<plugin id>:<name>` kimlikleriyle
  `register_record_type`) veya projenin ya da bir bileşenin `extensions` alanında
  eklentinin `id` değeri altında tutun; böylece proje bu eklentiyi gerektirdiğini
  kaydeder. Bkz. [Projenin gereksinimleri](index.md#project-requirements).
