# Widget WiFi

Widget de escritorio para Linux (GNOME/Ubuntu) que muestra los **dispositivos conectados a tu red WiFi** con su **nombre, dirección MAC e IP**, y se re-escanea solo cada 1 a 3 minutos (configurable, mínimo 60 segundos).

Al igual que el widget de ping, vive en la capa del escritorio: se ve **sobre el fondo de pantalla** y queda **detrás** de las ventanas normales. No aparece en la barra de tareas ni roba el foco.

---

## Índice

1. [Características](#características)
2. [Cómo descubre los equipos](#cómo-descubre-los-equipos)
3. [Requisitos](#requisitos)
4. [Instalación rápida](#instalación-rápida)
5. [Instalación manual paso a paso](#instalación-manual-paso-a-paso)
6. [Arranque automático al iniciar sesión](#arranque-automático-al-iniciar-sesión)
7. [Uso y controles](#uso-y-controles)
8. [Opciones de línea de comandos](#opciones-de-línea-de-comandos)
9. [Dónde se guarda el estado](#dónde-se-guarda-el-estado)
10. [Desinstalación](#desinstalación)
11. [Solución de problemas](#solución-de-problemas)
12. [Cómo funciona por dentro](#cómo-funciona-por-dentro)
13. [Estructura del proyecto](#estructura-del-proyecto)

---

## Características

- Detecta **automáticamente** la interfaz WiFi activa y su subred.
- Barrido ICMP en paralelo del `/24` para descubrir equipos encendidos.
- Lee la tabla ARP/vecinos para obtener **IP + MAC** reales.
- Resuelve **nombres** por DNS inverso y, si está disponible, por **mDNS** (`.local`).
- Si no hay nombre, muestra el **fabricante** a partir del OUI de la MAC (base IEEE del sistema).
- Marca tu propio equipo con `· tú`.
- Marca con un punto pulsante los equipos **recién aparecidos**.
- Re-escaneo automático configurable: **1, 1,5, 2, 3 o 5 minutos** (mínimo 60 s).
- Barra de progreso durante el escaneo y cuenta atrás hasta el siguiente.
- Se puede **arrastrar**; la posición, el intervalo y la opacidad se recuerdan.
- Reutiliza nombres ya vistos por MAC para no perderlos entre escaneos.
- Solo biblioteca estándar de Python (`tkinter`) y herramientas del sistema (`ip`, `ping`).
- Sin root y sin dependencias de Python instalables por `pip`.

---

## Cómo descubre los equipos

Sin permisos de administrador, solo con utilidades estándar:

1. **Interfaz**: lee `ip -j addr` y `ip -j route` para elegir la WiFi activa (o la que indiques con `--iface`).
2. **Subred**: calcula el rango a sondear (máximo un `/24` alrededor de tu IP).
3. **Barrido ICMP**: lanza `ping` en paralelo (64 hilos) para que los equipos respondan y aparezcan en la tabla ARP.
4. **Tabla ARP**: lee `ip -j neigh` y se queda con las entradas con MAC válida y estado alcanzable.
5. **Nombres**: prueba DNS inverso con `getent hosts` y mDNS con `avahi-resolve -a` si está instalado.
6. **Fabricante**: si no hay nombre, consulta `/usr/share/ieee-data/oui.txt` por el prefijo de la MAC. Las MAC aleatorias (bit local activo) se etiquetan como *MAC aleatoria*.

Los equipos que no responden a ICMP pero están en la tabla ARP pueden aparecer igualmente marcados como vistos "hace rato".

---

## Requisitos

### Sistema operativo

Probado en **Ubuntu / GNOME sobre Wayland y X11**. Funciona en cualquier escritorio Linux que soporte ventanas de tipo `_NET_WM_WINDOW_TYPE_DESKTOP`.

### Paquetes necesarios

| Paquete | Para qué | Instalación |
|---|---|---|
| `python3` (3.10 o superior) | Ejecutar el widget | `sudo apt install python3` |
| `python3-tk` | Interfaz gráfica (tkinter) | `sudo apt install python3-tk` |
| `iproute2` | Comandos `ip` | `sudo apt install iproute2` |
| `iputils-ping` | Comando `ping` | `sudo apt install iputils-ping` |

### Paquetes opcionales (mejoran el resultado)

| Paquete | Para qué | Instalación |
|---|---|---|
| `avahi-utils` | Resolver nombres `.local` por mDNS | `sudo apt install avahi-utils` |
| `ieee-data` | Base de fabricantes por OUI | `sudo apt install ieee-data` |

Instalación de todo lo necesario y recomendado en Ubuntu/Debian:

```bash
sudo apt update
sudo apt install python3 python3-tk iproute2 iputils-ping avahi-utils ieee-data
```

En Fedora:

```bash
sudo dnf install python3 python3-tkinter iproute iputils avahi-tools ieee-data
```

En Arch:

```bash
sudo pacman -S python tk iproute2 iputils avahi
```

### Comprobación rápida

```bash
python3 -c "import tkinter; print('tkinter OK')"
ip -j addr | head -c 80; echo
ping -c 1 -W 1 1.1.1.1
```

Si todo responde, tienes lo necesario.

---

## Instalación rápida

```bash
git clone https://github.com/cruzangel485/wifi-widget.git
cd wifi-widget
bash install_wifi_widget.sh
```

El instalador:

1. Comprueba que `python3` y `tkinter` existen.
2. Da permisos de ejecución a `wifi_widget.py`.
3. Crea el lanzador en `~/.local/share/applications/wifi-widget.desktop`.
4. Crea el arranque automático en `~/.config/autostart/wifi-widget.desktop`.
5. Lanza el widget ahora (salvo que uses `--no-start`).

El primer escaneo tarda unos segundos: verás la barra azul con el progreso.

---

## Instalación manual paso a paso

### 1. Descargar el proyecto

```bash
git clone https://github.com/cruzangel485/wifi-widget.git
cd wifi-widget
```

También puedes bajar el ZIP desde GitHub y descomprimirlo.

### 2. Dar permisos de ejecución

```bash
chmod +x wifi_widget.py install_wifi_widget.sh
```

### 3. Probar un escaneo por consola (sin interfaz)

Sirve para comprobar que descubre equipos antes de abrir la ventana:

```bash
python3 wifi_widget.py --once
```

Salida de ejemplo:

```
Interfaz wlo1 — 7 equipos
IP               MAC                 ESTADO     NOMBRE
198.51.100.1      aa:bb:cc:dd:ee:ff   REACHABLE  router.lan
198.51.100.23     11:22:33:44:55:66   REACHABLE  portatil
...
```

### 4. Abrir el widget

```bash
python3 wifi_widget.py
```

Debería aparecer en la esquina superior derecha. Ciérralo con **clic derecho → Salir**.

### 5. Crear el lanzador de aplicaciones (opcional)

Crea `~/.local/share/applications/wifi-widget.desktop` cambiando `TU_USUARIO` por tu usuario:

```ini
[Desktop Entry]
Type=Application
Name=Widget WiFi
Comment=Dispositivos conectados a la red wifi (nombre, MAC e IP)
Exec=/usr/bin/python3 /home/TU_USUARIO/wifi-widget/wifi_widget.py --interval 120
Path=/home/TU_USUARIO/wifi-widget
Icon=network-wireless
Terminal=false
StartupNotify=false
Categories=Network;Monitor;
```

Después:

```bash
update-desktop-database ~/.local/share/applications
```

### 6. Arranque automático

La forma más fácil es dejar que el instalador lo cree:

```bash
bash install_wifi_widget.sh --no-start
```

O crea a mano `~/.config/autostart/wifi-widget.desktop` con el contenido del lanzador más:

```ini
NoDisplay=true
X-GNOME-Autostart-enabled=true
X-GNOME-Autostart-Delay=5
```

---

## Arranque automático al iniciar sesión

El instalador registra el widget en `~/.config/autostart/` con un retardo de 5 segundos para no competir con el resto de la sesión.

### Comprobar que está registrado

```bash
cat ~/.config/autostart/wifi-widget.desktop
```

Debe apuntar a la ruta absoluta de `wifi_widget.py`.

### Desactivarlo sin borrarlo

Edita el `.desktop` y pon:

```ini
X-GNOME-Autostart-enabled=false
```

O usa **Startup Applications** si la tienes:

```bash
sudo apt install gnome-startup-applications
gnome-session-properties
```

### Cambiar el intervalo al arrancar

Edita la línea `Exec` del `.desktop`:

```ini
Exec=/usr/bin/python3 /home/TU_USUARIO/wifi-widget/wifi_widget.py --interval 60
```

El mínimo permitido es **60 segundos**; valores menores se elevan a 60.

---

## Uso y controles

| Acción | Qué hace |
|---|---|
| **Arrastrar con clic izquierdo** | Mueve el widget; la posición se guarda. |
| **Doble clic** | Alterna opacidad entre 0,95 y 0,74. |
| **Clic derecho** | Menú: actualizar ahora, intervalo de escaneo (1–5 min), salir. |

### Lectura del widget

- **Cabecera**: `◉ WIFI`, nombre de la interfaz y, a la derecha, número de equipos y cuenta atrás hasta el próximo escaneo.
- **Barra superior**: azul pulsante mientras escanea, verde en reposo.
- **Cada fila**:
  - punto de color (azul = este equipo, verde = activo, ámbar = visto hace rato),
  - **nombre** (o fabricante / *Desconocido*),
  - **IP** a la derecha,
  - **MAC** debajo,
  - fabricante o aviso *hace rato* a la derecha.
- Los equipos nuevos parpadean durante 90 segundos.
- Si hay más equipos que filas caben en pantalla, aparece `+ N dispositivos más`.

---

## Opciones de línea de comandos

```bash
python3 wifi_widget.py --help
```

| Opción | Por defecto | Descripción |
|---|---|---|
| `--iface` | automática | Interfaz WiFi a usar (p. ej. `wlo1`, `wlp2s0`). |
| `--interval` | `120` | Segundos entre escaneos. Mínimo `60`. |
| `--timeout` | `1.0` | Segundos de espera por ping en el barrido. |
| `--opacity` | `0.95` | Opacidad inicial entre 0,4 y 1. |
| `--once` | — | Hace un solo escaneo y lo imprime por consola, sin ventana. |

### Ejemplos

```bash
# Escaneo único para comprobar qué ve
python3 wifi_widget.py --once

# Escanear cada minuto
python3 wifi_widget.py --interval 60

# Forzar una interfaz concreta
python3 wifi_widget.py --iface wlp2s0

# Red lenta: más margen por ping
python3 wifi_widget.py --timeout 2
```

---

## Dónde se guarda el estado

```
~/.config/wifi-widget/state.json
```

Guarda posición, intervalo, opacidad y los nombres aprendidos por MAC:

```json
{
  "x": 1180,
  "y": 48,
  "interval": 120,
  "opacity": 0.95,
  "names": {"aa:bb:cc:dd:ee:ff": "router.lan"}
}
```

Para restablecer todo:

```bash
rm ~/.config/wifi-widget/state.json
```

---

## Desinstalación

### Quitar del arranque y detenerlo

```bash
bash install_wifi_widget.sh --remove
```

### Borrado completo

```bash
bash install_wifi_widget.sh --remove
rm -rf ~/wifi-widget
rm -rf ~/.config/wifi-widget
rm -f ~/.local/share/applications/wifi-widget.desktop
```

---

## Solución de problemas

### `ERROR: no hay interfaz wifi con IPv4`

- Comprueba que estás conectado por WiFi (no solo Ethernet):

  ```bash
  ip -brief addr
  ```

- Si tu interfaz no es `wlan0`/`wlo1`, pásala explícitamente:

  ```bash
  python3 wifi_widget.py --iface TU_INTERFAZ
  ```

### No aparece ningún dispositivo

- Haz un barrido manual para ver si hay respuesta:

  ```bash
  ping -c 1 -W 1 198.51.100.1
  ip neigh
  ```

- Algunos routers aíslan a los clientes (AP isolation): no podrás verlos aunque estén conectados.
- Si la red es más grande que un `/24`, el widget solo sondea tu `/24` para no tardar minutos.

### Los nombres salen como *Desconocido*

- Instala `avahi-utils` para mDNS:

  ```bash
  sudo apt install avahi-utils
  ```

- Instala `ieee-data` para fabricantes:

  ```bash
  sudo apt install ieee-data
  ```

- El DNS inverso depende de tu router; muchos no lo ofrecen.

### Todo aparece como *MAC aleatoria*

Es normal en móviles y portátiles modernos con MAC privada por red. No es un error del widget.

### El widget no aparece

- Comprueba el proceso:

  ```bash
  pgrep -af wifi_widget.py
  ```

- Lánzalo desde terminal para ver errores:

  ```bash
  python3 wifi_widget.py
  ```

- En Wayland, si no ves la ventana de escritorio, prueba una sesión **X11**.

### El escaneo tarda mucho

Baja el tiempo de espera o usa una interfaz concreta:

```bash
python3 wifi_widget.py --timeout 0.5 --iface wlo1
```

### Falta `tkinter`

```bash
sudo apt install python3-tk
```

---

## Cómo funciona por dentro

1. `pick_wifi_iface()` elige la WiFi con IPv4 (preferida, ruta por defecto o primera disponible).
2. `scan_network()` calcula el `/24`, hace el barrido ICMP en paralelo y lee `ip neigh`.
3. Descarta entradas ARP caducadas que ya no responden y añade tu propio equipo con la MAC de `/sys/class/net/<iface>/address`.
4. Resuelve nombres en paralelo (DNS + mDNS) y el fabricante por OUI.
5. El hilo de interfaz redibuja cada 200 ms y decide cuándo toca el siguiente escaneo según el intervalo.
6. Los nombres aprendidos se cachean por MAC para sobrevivir a escaneos sin DNS.

Todo el trabajo pesado ocurre en hilos aparte: la ventana nunca se bloquea durante el escaneo.

---

## Estructura del proyecto

```
wifi-widget/
├── wifi_widget.py            # el widget (Python + tkinter)
├── install_wifi_widget.sh    # instalador de autostart y lanzador
├── README.md                 # este archivo
└── .gitignore
```

---

Hecho para ver de un vistazo quién anda en la WiFi. Si algo no aparece como esperas, abre una *issue* con la salida de `python3 wifi_widget.py --once` y el modelo de tu router.

---

<div align="center">

**Telonious** · [www.rph.cu](https://www.rph.cu)

</div>
