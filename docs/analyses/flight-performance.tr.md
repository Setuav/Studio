# Uçuş Performansı

Uçuş Performansı analizi, sabit kanatlı bir uçağın kararlı düz uçuş zarfını bir hava hızı
aralığında hesaplar. Uçağın kütlesini, aerodinamik polarını ve elektrikli güç
aktarımını birleştirir. Her hava hızında sürüklemeyi ve gerekli gücü, uçağın güç
aktarımı varsa gazı, batarya yükünü, tırmanmayı, uçuş süresini ve menzili de verir.

Bir analizin nasıl eklenip çalıştırıldığı için bkz. [Analizler](index.md).

## Girdiler {#inputs}

Analiz projeden üç şey okur:

- **Kütle**: araç bileşenlerinin [Kütle ve Denge](../modeling/mass-balance.md)
  sayfasında gösterilen toplam kütlesi ve **Faydalı Yük**. Kütle sıfırsa analiz hatayla
  durur.
- **Aerodinamik**: uçağın AeroBuildup alfa taramaları; [Aerodinamik](aerodynamics.md)
  eklentisinin hesaplama motoruyla, **Polar Hava Hızı** ve **İrtifa** değerlerinde,
  **Polarda En Küçük Hücum Açısı** ile **Polarda En Büyük Hücum Açısı** arasında, uçağı
  dengeleyen irtifa dümeni açılarında çalıştırılır. Uçakta en az bir
  [taşıyıcı yüzey](../modeling/lifting-surface.md), dengelenmesi için de bir irtifa
  dümeni, elevon veya ruddervator olmalıdır.
- **Güç aktarımı**: projenin bütün itki üniteleri ve bataryaları, [İtki
  Analizleri](propulsion.md) sayfasındaki gibi birleştirilir. Bütün itki üniteleri aynı
  gazda, tek bir hatta paralel bağlı batarya paketleriyle çalışır. Projede ne itki
  ünitesi ne batarya varsa analiz yalnızca aerodinamik sonuç verir. Biri var, diğeri
  yoksa analiz hatayla durur.

## Parametreler {#parameters}

| Parametre | Birim | Varsayılan | Açıklama |
|---|---|---|---|
| Faydalı Yük | g | 0 | Bileşen kütlelerine ek olarak taşınan kütle. 0 ile 100000 arası. |
| İrtifa | m | 0 | Uçuş irtifası. −500 ile 15000 arası. |
| Sıcaklık | °C | 15 | Ortam sıcaklığı. −50 ile 60 arası. |
| En Düşük Hız | m/s | 8 | Taranan en düşük hava hızı. Tarama perdövites payının altından başlamaz. 1 ile 100 arası. |
| En Yüksek Hız | m/s | 35 | Taranan en yüksek hava hızı. 5 ile 200 arası. |
| Hız Adımı | m/s | 0.25 | Taramadaki hava hızı artışı. 0.05 ile 5 arası. |
| Perdövites Payı | × | 1.15 | Taranan en düşük hava hızı, perdövites hızının katı olarak. 1 ile 2 arası. |
| Batarya Şarj Durumu | % | 100 | Uçuşun başındaki şarj durumu. 1 ile 100 arası. |
| İniş Yedeği | % | 20 | Süre ve menzil uçuşlarının sonunda kalan şarj durumu; **Batarya Şarj Durumu** değerinden küçüktür. 0 ile 99 arası. |
| Polar Hava Hızı | m/s | 15 | AeroBuildup polarının hava hızı. Poların Reynolds sayılarını belirler. 1 ile 200 arası. |
| Polarda En Küçük Hücum Açısı | ° | −8 | Polardaki ilk hücum açısı. −30 ile 30 arası. |
| Polarda En Büyük Hücum Açısı | ° | 25 | Polardaki son hücum açısı. Perdövitese ulaşmalıdır. 0 ile 45 arası. |
| Polarda Hücum Açısı Adımı | ° | 0.5 | Polardaki hücum açısı artışı. 0.1 ile 5 arası. |

## Yöntem {#method}

### Simgeler {#symbols}

| Simge | Birim | Anlamı |
|---|---|---|
| \(m\) | kg | Uçuş kütlesi: bileşen kütleleri ve **Faydalı Yük** |
| \(g_0\) | m/s² | Standart yer çekimi, 9.80665 |
| \(W\) | N | Ağırlık, \(W = m\,g_0\) |
| \(\rho\) | kg/m³ | Hava yoğunluğu |
| \(p\) | Pa | **İrtifa** değerindeki ISA basıncı |
| \(T\) | K | **Sıcaklık** değerinden hava sıcaklığı |
| \(R\) | J/(kg·K) | Kuru havanın gaz sabiti, 287.05287 |
| \(S\) | m² | Poların referans alanı |
| \(V\) | m/s | Hava hızı |
| \(q\) | Pa | Dinamik basınç, \(q = \tfrac{1}{2}\rho V^2\) |
| \(C_L\) | — | Taşıma katsayısı |
| \(C_D\) | — | Sürükleme katsayısı |
| \(C_{L,\max}\) | — | Dengelenmiş uçağın en yüksek taşıma katsayısı |
| \(C_m\) | — | Ağırlık merkezine göre yunuslama momenti katsayısı |
| \(\delta_e\) | ° | İrtifa dümeni açısı; firar kenarı aşağı pozitiftir ve kontrol yüzeyinin **Yüzey Açısı** değerine eklenir |
| \(D\) | N | Sürükleme |
| \(P_\text{req}\) | W | Gerekli güç |
| \(T_\text{av}\) | N | Mevcut itki |
| \(P_\text{av}\) | W | Mevcut güç |
| \(P_\text{bat}\) | W | Düz uçuşta batarya gücü |
| \(k_s\) | — | **Perdövites Payı** |
| \(\dot h\) | m/s | Tırmanma oranı |
| \(\gamma\) | ° | Tırmanma açısı |
| \(t\) | s | Uçuş süresi |
| \(R_\text{range}\) | m | Menzil |

### Hava yoğunluğu {#air-density}

Basınç, **İrtifa** değerinde ISA profilini izler. Yoğunluk, girdiğiniz sıcaklığı
kullanır:

\[
\rho = \frac{p}{R\,T}
\]

### İrtifa dümeni açısı {#elevator-angle}

Düz uçuşta ağırlık merkezine göre yunuslama momenti sıfırdır. Analiz, her taşıma
katsayısında bunu sağlayan irtifa dümeni açısını bulur:

\[
C_m(C_L,\ \delta_e) = 0
\]

Moment, [statik marjı](aerodynamics.md#stability) da veren modelden gelir: taşıyıcı
yüzeyler, kanadın kuyruktaki aşağı akımını (downwash) içeren girdap kafesiyle; gövdeler,
boomlar ve podlar AeroBuildup ile hesaplanır. Moment, −25° ile 25° arasında beş irtifa
dümeni açısında ve dört hücum açısında hesaplanır; aralarında doğrusal ara değer bulunur.

Sınır, yukarı veya aşağı 25°'dir. Uçağın daha fazlasına ihtiyacı olan yerde irtifa dümeni
sınırda kalır ve analiz bunu **Sorunlar** penceresinde bir uyarıyla bildirir.

İrtifa dümeni, elevon veya ruddervator yoksa ya da bileşenlerin kütlesi, dolayısıyla
ağırlık merkezi yoksa uçak dengelenmez ve \(\delta_e = 0\) olur. Hangisi olduğunu
**Sorunlar** söyler.

### Aerodinamik polar {#aerodynamic-polar}

AeroBuildup taramaları her hücum açısında \(C_L\) ve \(C_D\) değerlerini verir. Gereken
açıları kapsayan, aralarında en çok 4° olan birkaç irtifa dümeni açısının her birinde bir
tarama yapılır. Bir taramanın yalnızca yakınsayan ve perdövitese kadar olan noktaları
kullanılır; perdövites, en az \(\max(0.02\,C_L,\ 0.01)\) kadar olan ilk düşüşten önceki
en yüksek \(C_L\) değeridir. \(\delta_e = 0\) taramasında böyle bir düşüş yoksa tarama
perdövitese ulaşmamıştır ve analiz, **Polarda En Büyük Hücum Açısı** değerini artırmanızı
isteyen bir hatayla durur.

Çok yukarı dönmüş bir elevon perdövitesi geciktirir; bu yüzden diğer taramalar,
\(\delta_e = 0\)'daki perdövites açısının en az 10° ötesine gider. Taşımanın orada da hiç
düşmediği yerde o perdövites açısı alınır.

- Dengelenmiş uçağın \(C_D(C_L)\) eğrisi, hesaplanan noktalar arasında, \(C_L\)
  değerinin gerektirdiği \(\delta_e\)'de doğrusal ara değerle bulunur.
- \(C_{L,\max}\), kendi \(\delta_e\) değerindeki en yüksek \(C_L\)'ye ulaşan taşıma
  katsayısıdır ve \(\delta_e = 0\)'daki en yüksek \(C_L\) değerini aşmaz.
- \(S\), katsayıların bölündüğü referans alandır: ana kanadın planform alanı. Bkz.
  [Referans değerler](aerodynamics.md#reference-values).

En yüksek hızdaki düz uçuş, taramanın başladığı değerden düşük bir \(C_L\)
gerektiriyorsa analiz, **Polarda En Küçük Hücum Açısı** veya **En Yüksek Hız** değerini
azaltmanızı isteyen bir hatayla durur.

### Perdövites hızı ve tarama {#stall-speed-and-sweep}

\[
V_\text{stall} = \sqrt{\frac{2\,W}{\rho\,S\,C_{L,\max}}}
\]

Tarama \(\max(V_\text{min},\ k_s V_\text{stall})\) hızından başlar ve **Hız Adımı** ile
**En Yüksek Hız** değerine kadar ilerler; \(V_\text{min}\), **En Düşük Hız** değeridir.
Taramada en az iki nokta olmalıdır.

### Düz uçuş {#level-flight}

Her hava hızında taşıma ağırlığa, itki sürüklemeye eşittir:

\[
C_L = \frac{W}{q\,S}, \qquad
D = q\,S\,C_D(C_L), \qquad
P_\text{req} = D\,V
\]

### Güç aktarımı {#powertrain}

Analiz her hava hızında güç aktarımını PyThrust ile çözer; bkz.
[Güç aktarımı modeli](propulsion.md#powertrain-model).

1. **Kullanılabilir gaz aralığı.** Güç aktarımı, %5 ile %100 arasında eşit aralıklı 20 gaz
   değerinde çözülür. Aralık, uygulanabilir en düşük gazdan en yükseğine uzanır; iki ucu
   da ikiye bölme yöntemiyle inceltilir. Aralığın altında pervane, bu hava hızında
   verisinin dışında çalışır. Üstünde bir motor veya batarya akım sınırını aşar.
2. **Mevcut itki.** \(T_\text{av}\), kullanılabilir aralığın üst ucundaki itkidir ve
   \(P_\text{av} = T_\text{av}\,V\) olur. Kullanılabilir aralık yoksa
   \(T_\text{av} = 0\).
3. **Düz uçuş gazı.** Bir kök arama, kullanılabilir aralıkta itkisi \(D\) değerine eşit
   olan gazı bulur. \(P_\text{bat}\) ve akım bu gazda alınır.

Kullanılabilir aralık varsa, \(D\) itkisi bu aralığın itkileri içindeyse ve düz uçuş
gazındaki çalışma noktası uygulanabilirse nokta **uygulanabilir** sayılır. \(D\), aralığın
üst ucundaki itkiden büyükse **Gaz** sütunu aralığın üst ucunu gösterir. \(D\), alt
ucundaki itkiden küçükse alt ucunu gösterir. Kullanılabilir aralık yoksa 0 gösterir.

### Tırmanma {#climb}

Artan güç uçağı yükseltir:

\[
\dot h = \frac{\max(0,\ P_\text{av} - P_\text{req})}{W}, \qquad
\gamma = \arcsin\!\left(\min\!\left(1,\ \frac{\dot h}{V}\right)\right)
\]

Uygulanabilir olmayan noktalarda ikisi de 0'dır.

### Uçuş süresi ve menzil {#endurance-and-range}

Uçuş süresi \(t\), batarya paketlerinin **Batarya Şarj Durumu** değerinden başlayıp ilk
paket **İniş Yedeği** değerine inene kadar sabit \(P_\text{bat}\) gücünü sağladığı
süredir. Bir paket kesme gerilimine veya akım sınırına ulaşırsa uçuş daha erken biter.
PyThrust deşarjı paketlerin açık devre gerilimi ve direnç eğrileriyle integre eder; yani
gerilim düşümü kayıpları dahildir.

\[
R_\text{range} = V\,t
\]

Uygulanabilir olmayan noktalarda ikisi de 0'dır.

### Karakteristik hızlar {#characteristic-speeds}

| Hız | Nasıl bulunur |
|---|---|
| Perdövites Hızı | Yukarıdaki \(V_\text{stall}\). |
| En İyi L/D Hızı | \(\sqrt{2W / (\rho\,S\,C_L^*)}\); \(C_L^*\), dengelenmiş polardaki en yüksek \(C_L/C_D\) noktasının \(C_L\) değeridir. |
| En Düşük Güç Hızı | \(P_\text{req}\) değerinin en düşük olduğu taranan hava hızı. |
| En Uzun Uçuş Süresi Hızı | \(P_\text{bat}\) değerinin en düşük olduğu uygulanabilir hava hızı. |
| En Uzun Menzil Hızı | Menzilin en uzun olduğu uygulanabilir hava hızı. |
| En İyi Tırmanma Hızı | Tırmanma oranının en yüksek olduğu uygulanabilir hava hızı. |
| En Yüksek Düz Uçuş Hızı | \(T_\text{av}\) değerinin \(D\) değerinin altına indiği hava hızı; \(T_\text{av} \ge D\) olan son uygulanabilir noktadan sonra doğrusal ara değerle bulunur. |

\((L/D)_\max\), dengelenmiş polardaki en yüksek \(C_L/C_D\) değeridir.

## Sonuçlar {#results}

### Uçuş Zarfı tablosu {#envelope-table}

**Uçuş Zarfı** tablosunda taranan her hava hızı için bir satır vardır. **Mevcut İtki** ve
sonraki sütunlar yalnızca projede güç aktarımı varsa görünür.

| Sütun | Birim | Açıklama |
|---|---|---|
| Hava Hızı | m/s | Taranan hava hızı \(V\). |
| CL | — | Düz uçuştaki taşıma katsayısı \(C_L\). |
| İrtifa Dümeni | ° | Uçağı dengeleyen irtifa dümeni açısı \(\delta_e\). Uçak dengelenmemişse yer almaz; bkz. [İrtifa dümeni açısı](#elevator-angle). |
| Sürükleme | N | Sürükleme \(D\). |
| Gerekli Güç | W | \(P_\text{req} = D\,V\). |
| Mevcut İtki | N | \(T_\text{av}\), kullanılabilir gaz aralığının üst ucundaki itki. |
| Mevcut Güç | W | \(P_\text{av} = T_\text{av}\,V\). |
| Gaz | % | Düz uçuşu sürdüren gaz. |
| Batarya Gücü | W | \(P_\text{bat}\), düz uçuşta bataryalardan çekilen güç. |
| Akım | A | Düz uçuşta batarya akımı. |
| Tırmanma Oranı | m/s | \(\dot h\). |
| Tırmanma Açısı | ° | \(\gamma\). |
| Uçuş Süresi | min | \(t\). |
| Menzil | km | \(R_\text{range}\). |
| Uygulanabilir | — | Güç aktarımının bu hava hızında düz uçuşu sürdürüp sürdüremediği. |

Uygulanabilir olmayan noktalarda **Batarya Gücü**, **Akım**, **Tırmanma Oranı**,
**Tırmanma Açısı**, **Uçuş Süresi** ve **Menzil** 0'dır.

### Grafikler {#plots}

Bütün grafiklerin x ekseninde hava hızı vardır. Projede güç aktarımı varsa uygulanabilir
olmayan hava hızları gölgelenir.

| Grafik | Seriler | Gösterildiği yer |
|---|---|---|
| Güç | Gerekli (W); Mevcut (W) | Her zaman; Mevcut yalnızca güç aktarımı varsa |
| İtki Dengesi | Sürükleme (N); Mevcut İtki (N) | Her zaman; Mevcut İtki yalnızca güç aktarımı varsa |
| Tırmanma Oranı | Tırmanma Oranı (m/s) | Güç aktarımı varsa |
| Uçuş Süresi | Uçuş Süresi (min) | Güç aktarımı varsa |
| Menzil | Menzil (km) | Güç aktarımı varsa |
| Gaz | Sol eksende Akım (A); sağ eksende kesikli çizgiyle Gaz (%) | Güç aktarımı varsa |

### Özet {#summary}

| Öğe | Birim | Gösterildiği yer |
|---|---|---|
| Uçuş Kütlesi | g | Her zaman |
| Hava Yoğunluğu | kg/m³ | Her zaman |
| Kanat Alanı | dm² | Her zaman; bu \(S\) değeridir |
| En Yüksek Taşıma (CL,max) | — | Her zaman |
| En Yüksek L/D | — | Her zaman |
| Perdövites Hızı | m/s | Her zaman |
| En İyi L/D Hızı | m/s | Her zaman |
| En Düşük Güç Hızı | m/s | Her zaman |
| Batarya Açık Devre Gerilimi | V | Güç aktarımı varsa; **Batarya Şarj Durumu** değerinde hattın açık devre gerilimi |
| En Yüksek Düz Uçuş Hızı | m/s | Güç aktarımı varsa |
| Taramadaki En Yüksek Hız | — | Güç aktarımı varsa; tarama, itki sürüklemenin altına inmeden biterse **Hayır** olur ve **En Yüksek Düz Uçuş Hızı** yalnızca son uygulanabilir hava hızıdır |
| Düz Uçuş Yapılabilir | — | Güç aktarımı varsa; hiçbir hava hızı uygulanabilir değilse **Hayır** |
| En Uzun Uçuş Süresi Hızı, En Uzun Uçuş Süresi | m/s, min | Uygulanabilir nokta varsa |
| En Uzun Menzil Hızı, En Uzun Menzil | m/s, km | Uygulanabilir nokta varsa |
| Seyirde Batarya Gücü, Seyirde Akım, Seyirde Gaz | W, A, % | Uygulanabilir nokta varsa; en uzun menzil hızındaki değerler |
| En İyi Tırmanma Hızı, En Yüksek Tırmanma Oranı | m/s, m/s | Uygulanabilir nokta varsa |
| En Büyük Tırmanma Açısı | ° | Uygulanabilir nokta varsa |
| Not | — | Simetriği alınan bir yüzeyin iki kanat olarak modellenmesi gerektiyse; bkz. [Geometrinin dönüştürülmesi](aerodynamics.md#geometry-conversion) |

## Varsayımlar ve sınırlar {#assumptions-and-limits}

- Uçuş kararlı, düz ve ivmesizdir: taşıma ağırlığa, itki sürüklemeye eşittir. İtki hattı
  uçuş yolu boyunca alınır.
- Polar bir kez, **Polar Hava Hızı** değerinde hesaplanır. Reynolds sayıları taranan hava
  hızıyla değişmez.
- İrtifa dümeni yalnızca aerodinamik momenti dengeler. İtkinin momenti ve kuyruktaki
  pervane izi hesaba katılmaz; **Faydalı Yük** ağırlık merkezini değiştirmez.
- Girdap kafesi viskoz değildir; bu yüzden gerçek bir irtifa dümeni biraz daha büyük bir
  açı ister.
- Kütle uçuş boyunca sabittir.
- Taramadan gelen karakteristik hızlar taranan hava hızlarıdır; bu yüzden hassasiyetleri
  **Hız Adımı** kadardır. Yalnızca **Perdövites Hızı**, **En İyi L/D Hızı** ve **En Yüksek
  Düz Uçuş Hızı** tarama noktaları arasında hesaplanır.
- Tırmanmadaki sürükleme, aynı hava hızındaki düz uçuşun sürüklemesidir.
- Uçuş süresi ve menzil, bütün uçuşta sabit batarya gücü varsayar; kalkış, tırmanma ve
  alçalma yoktur.
