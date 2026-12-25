# Kurulum

## Yayımlanan sürümü kurma {#install-a-release}

Sisteminize uygun dosyayı [sürümler](https://github.com/Setuav/Studio/releases) sayfasından
indirin. Adlar `setuav-studio-` ve sürümle başlar.

| Sistem | Dosya | İçerik |
|---|---|---|
| Windows, x86_64 | `…-windows-x86_64.exe` | Kurulum programı |
| | `…-windows-x86_64.zip` | Program klasörü |
| Linux, x86_64 | `…-linux-x86_64.AppImage` | Tek dosyada program |
| | `…-linux-x86_64.tar.gz` | Program klasörü |
| macOS, Apple silicon | `…-macos-arm64.dmg` | Disk görüntüsü |
| | `…-macos-arm64.app.zip` | Uygulama |

Her dosyanın yanındaki `.sha256` dosyasında sağlama toplamı vardır.

**Windows.** Kurulum programını çalıştırın; yönetici izni ister. Program kod imzalı
olmadığı için Windows SmartScreen uyarabilir: **Ek bilgi**'yi, ardından **Yine de
çalıştır**'ı seçin. `.zip` dosyasını kullanıyorsanız klasörü çıkarın ve içindeki
`Setuav Studio.exe` dosyasını başlatın.

**Linux.** AppImage dosyasını çalıştırılabilir yapın ve başlatın:

```bash
chmod +x setuav-studio-*-linux-x86_64.AppImage
./setuav-studio-*-linux-x86_64.AppImage
```

`.tar.gz` dosyasını kullanıyorsanız klasörü çıkarın ve içindeki `setuav-studio` dosyasını
başlatın.

**macOS.** **Setuav Studio**'yu disk görüntüsünden **Uygulamalar** klasörüne kopyalayın.
Uygulama noter onaylı (notarized) olmadığı için macOS ilk başlatmayı engeller: **Sistem
Ayarları → Gizlilik ve Güvenlik** bölümünde izin verin.

## Güncelleme {#update}

Studio yeni sürümleri haber verir. Windows kurulum programıyla kurulduysa veya AppImage'dan
çalışıyorsa onları kendisi kurar; bkz. [Güncellemeler](../user-guide/interface.md#updates).
Studio 0.3.1 bunu yapmaz: yeni sürümü onun üzerine kurun.

## `.suav` dosyalarını açma {#open-suav-files}

Bir `.suav` dosyasına çift tıklayınca Studio'da açılır. Windows kurulum programı ve macOS
uygulaması bu dosyaları Studio'ya bağlar. Linux'ta önce AppImage'ı, AppImage dosyalarını
sisteme ekleyen bir araçla masaüstünün menüsüne ekleyin; masaüstü girdisi dosya türünü
bildirir.

## Kaynaktan kurma {#install-from-source}

Bunun için Python 3.12 veya daha yenisi, [`uv`](https://docs.astral.sh/uv/) ve 3B
Görüntüleyici için OpenGL'i olan bir masaüstü gerekir.

```bash
git clone https://github.com/Setuav/Studio.git
cd Studio
uv sync --locked
uv run --locked setuav-studio
```

Bir projeyi doğrudan açmak için yolunu verin:

```bash
uv run --locked setuav-studio path/to/project.suav
```

!!! note "Elle kurulan eklentiler"
    `uv sync`, ortama kendinizin kurduğu paketleri, örneğin geliştirmekte olduğunuz bir
    eklentiyi kaldırır. Sonrasında onları yeniden kurun veya onları yerinde bırakan
    `uv run --locked` komutunu kullanın.

[İlk Tasarım](first-design.md) ile devam edin.
