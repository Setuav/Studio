# Paketleme ve Yayımlama

Bir eklenti, Python wheel paketi olarak dağıtılır. Kullanıcılar onu Eklenti
Yöneticisi'nden veya `setuav-studio plugin install` ile, bir paket dizininden paket
adıyla ya da wheel dosyasından kurar.

## Sürümler {#versions}

`pyproject.toml` içindeki `setuav-studio` gereksinimi, eklentinin çalıştığı Studio
sürümlerini belirtir. 1.0'dan önce Studio, eklenti arayüzünü her ara sürümde
değiştirebilir; bu yüzden 0.4 üzerinde yapılan bir eklenti `setuav-studio>=0.4,<0.5`
bildirir. `setuav-studio plugin new`, üzerinde çalıştığı Studio'nun gereksinimini yazar.
Sürüm adayı, sürümünden önce gelir: Studio 0.4.0rc3, `>=0.4` koşulunu sağlamaz; onda
denenecek bir eklenti `>=0.4.0rc3` bildirir.
Studio, başka sürümler için yapılmış bir eklentiyi etkinleştirmez ve kurmaz.

PySide6 ve NumPy gibi Studio'nun kendi paketleri eklentilerle ortaktır ve yeniden
kurulmaz. Bunlardan birinin Studio'dakinden farklı bir sürümünü isteyen eklenti,
paketi ve sürümü söyleyen bir iletiyle reddedilir. Diğer bağımlılıklar eklentinin
yanına kurulur.

Güncelleme, eklentiyi durdurur, modüllerini bellekten çıkarır ve yeni sürümü aynı
Studio içinde etkinleştirir; bu yüzden `deactivate(api)`, Studio'nun göremediklerini
bırakmalıdır. Derlenmiş bir modül iki kez yüklenemez: eklentide veya gerektirdiği bir
pakette böyle bir modül varsa yeni sürüm, Studio yeniden başlayınca yüklenir. Windows,
yüklü bir derlenmiş modülü değiştirmez; orada güncellemeden önce eklentiyi devre dışı
bırakıp Studio'yu yeniden başlatın.

## Derleme {#build}

```console
uv build
```

wheel dosyasını ve kaynak arşivini `dist/` klasörüne yazar. Kullanıcıların yapacağı
gibi denemek için wheel dosyasını kurun:

```console
setuav-studio plugin install dist/hover_power-0.1.0-py3-none-any.whl
setuav-studio plugin list
```

`setuav-studio plugin remove hover-power` ile yeniden kaldırın.

## Yayımlama {#publish}

Wheel dosyasını PyPI gibi bir paket dizinine yükleyin. Studio hem eklenti hem de
gerektirdiği her paket için yalnızca wheel kurar; sadece kaynak olarak yayımlanmış bir
bağımlılık kullanılamaz.

```console
uv publish
```

Kullanıcılar artık onu adıyla, isterlerse sürümüyle kurar:

```console
setuav-studio plugin install hover-power
setuav-studio plugin install "hover-power>=0.2"
```

Başka bir dizinden, örneğin bir şirketin dizininden kurmak için `install`, `update` ve
`sync` komutlarına `--index-url` verin ya da Eklenti Yöneticisi'nin de kullanması için
Studio'nun veri klasöründeki `settings.json` dosyasında `plugins/index_url` değerini
ayarlayın.

Paket adını yayımladıktan sonra değiştirmeyin: eklentiyi kullanan projeler onu kaydeder
ve böyle bir proje eklenti olmadan açılınca Studio o paketi kurmayı önerir.

## Güncelleme {#update}

`pyproject.toml` içindeki `version` değerini artırın, yeniden derleyip yayımlayın.
Eklenti Yöneticisi'ndeki **Eklentileri Güncelle** veya `setuav-studio plugin update`,
kullanıcının Studio'suna uyan en yeni sürümü kurar.
