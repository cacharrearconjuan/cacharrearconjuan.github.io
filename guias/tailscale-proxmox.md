---
titulo: Tailscale desde cero en Proxmox (puente a casa y exit node)
resumen: Tailscale en un LXC de Proxmox para entrar en tu red de casa desde fuera y salir a internet por tu conexión, sin abrir puertos y con CG-NAT. Con todos los comandos.
fecha: 2026-12-12
# video: https://www.youtube.com/watch?v=...
---

Tailscale crea una red privada entre tus aparatos (el móvil, el portátil, el servidor de casa…). Da igual dónde esté cada uno: se ven entre ellos como si estuvieran en el mismo router. **Sin abrir puertos**, aunque tu compañía te tenga en **CG-NAT**, cifrado y gratis para uso personal.

En esta guía montamos un contenedor LXC en Proxmox que hace dos trabajos:

- **Puente a tu red de casa** (*subnet router*): desde fuera entras a cualquier IP de casa (el router, Proxmox, Home Assistant, el NAS, Jellyfin, la PS5…) aunque ese aparato no tenga Tailscale.
- **Salida a internet** (*exit node*): todo el tráfico del móvil sale por la conexión de casa, como si estuvieras en ella.

Los comandos se escriben en la **consola del contenedor**. Cada bloque tiene su botón **Copiar**.

## Lo que necesitas

1. Un **Proxmox** (vale cualquier Linux que esté siempre encendido en casa, como una Raspberry Pi; los comandos de Tailscale son los mismos).
2. Una **cuenta de Tailscale**. Es gratis y se crea con Google, Microsoft, GitHub o Apple al iniciar sesión por primera vez.
3. Saber cuál es **tu red de casa**. En esta guía es `192.168.0.0/24` (todas las direcciones que empiezan por `192.168.0.`). Si la tuya es otra, cámbiala en los comandos: por ejemplo `192.168.1.0/24`.
4. Una **IP libre** para el contenedor. Aquí usamos `192.168.0.229`, con el router en `192.168.0.1`.

## 1. Descargar la plantilla de Debian 13

Un LXC no se instala con una ISO: parte de una **plantilla**, un Debian ya preparado que Proxmox descarga de su propio catálogo.

1. En el árbol de la izquierda, entra en el almacenamiento **local**.
2. **CT Templates › Templates**.
3. Busca `debian`, elige **debian-13-standard** y pulsa **Download**. Cuando salga `TASK OK`, cierra la ventana.

## 2. Crear el contenedor

Pulsa **Create CT** (arriba a la derecha) y rellena pestaña a pestaña:

| Pestaña | Qué se pone |
|---|---|
| General | **CT ID** `119` (pon uno que no tengas ocupado), **Hostname** `tailscale` (el nombre que quieras), **Unprivileged container** marcado y la **contraseña** de root (la tuya) |
| Template | `debian-13-standard` (la versión más reciente que te salga) |
| Disks | **Disk size** 8 GiB, en `local-zfs` (en tu almacenamiento de contenedores: suele ser `local-lvm` o `local-zfs`) |
| CPU | **Cores** 1 |
| Memory | **Memory** 1024 MiB y **Swap** 512 MiB |
| Network | **Bridge** `vmbr0` (el que venga por defecto), **IPv4 Static**, **IPv4/CIDR** `192.168.0.229/24` (una IP libre de tu red) y **Gateway** `192.168.0.1` (la IP de tu router) |
| DNS | **DNS servers** `192.168.0.1` (la IP de tu router, o la de tu AdGuard Home o Pi-hole) |
| Confirm | **Deja sin marcar «Start after created»**: antes hay que hacer el paso 3 |

Tailscale gasta poquísimo: con un núcleo, 1 GB de RAM y 8 GB de disco va sobrado. La **IP fija** es para que el servidor esté siempre en la misma dirección.

Ojo en **Disks**: Proxmox puede proponerte otro almacenamiento por defecto (a mí me salía el de las copias de seguridad, que está en red). Cámbialo al de tus contenedores.

## 3. Darle acceso a /dev/net/tun

Este es el paso que se salta casi todo el mundo. Tailscale necesita crear su propia tarjeta de red virtual con el dispositivo `tun`, y un contenedor sin privilegios no lo tiene. Sin esto, Tailscale funciona en un modo más lento y limitado.

1. Entra en el contenedor › **Resources** › **Add** › **Device Passthrough**.
2. En **Device Path** escribe `/dev/net/tun` y pulsa **Add**.
3. Tiene que salir la línea **Device (dev0) /dev/net/tun**.

## 4. Arrancar, entrar y actualizar

Pulsa **Start** y abre **Console**. Entra con el usuario `root` y la contraseña que pusiste.

Lo primero en cualquier Linux nuevo: actualizarlo. Y de paso instalamos `curl`, que hace falta para el instalador de Tailscale:

```bash
apt update && apt full-upgrade -y
apt install -y curl
```

## 5. Instalar Tailscale

El instalador oficial añade su repositorio y lo instala. Así luego se actualiza con el resto del sistema:

```bash
curl -fsSL https://tailscale.com/install.sh | sh
```

Al acabar pone `Installation complete!`.

## 6. Activar el reenvío de IP

Por defecto, Linux solo atiende el tráfico que va para él. Como este contenedor hace de puente, tiene que poder pasar tráfico de un lado a otro. Lo activamos y lo dejamos guardado para que siga así al reiniciar:

```bash
echo 'net.ipv4.ip_forward = 1' | tee -a /etc/sysctl.d/99-tailscale.conf
echo 'net.ipv6.conf.all.forwarding = 1' | tee -a /etc/sysctl.d/99-tailscale.conf
sysctl -p /etc/sysctl.d/99-tailscale.conf
```

Tiene que responder `net.ipv4.ip_forward = 1` y `net.ipv6.conf.all.forwarding = 1`.

## 7. Conectar y anunciar la red y el exit node

Cambia `192.168.0.0/24` por tu red si es otra:

```bash
tailscale up --advertise-routes=192.168.0.0/24 --advertise-exit-node
```

Sale un enlace `https://login.tailscale.com/a/…`. Ábrelo en el navegador, inicia sesión (la primera vez Tailscale crea tu red privada, la *tailnet*) y pulsa **Connect**. En la consola aparecerá `Success.`

Seguramente también salga este aviso:

```text
Warning: UDP GRO forwarding is suboptimally configured on eth0, UDP forwarding throughput capability will increase with a configuration change.
```

No pasa nada: lo arreglamos en el paso 9.

## 8. Aprobar la red y el exit node en el panel

Por seguridad, Tailscale no da por buenas la red ni la salida a internet hasta que tú las apruebas. **Si no lo haces, no funciona**: es otro de los fallos típicos.

1. Entra en el panel de Tailscale › **Machines**.
2. En tu contenedor, abre el menú **⋯** › **Edit route settings…**
3. Marca `192.168.0.0/24` y **Use as exit node**, y pulsa **Save**.
4. En el mismo menú **⋯**, pulsa **Disable key expiry**. Si no, cada seis meses Tailscale pide volver a iniciar sesión en el servidor, y un día dejará de funcionar sin avisar.

El equipo tiene que salir como **Connected**, con las etiquetas **Expiry disabled · Subnets · Exit Node**.

## 9. Ajuste de rendimiento: UDP GRO (opcional, recomendado)

Tailscale recomienda este ajuste en los equipos que hacen de puente o de exit node. Hace que la tarjeta de red agrupe los paquetes UDP antes de reenviarlos, en vez de ir uno a uno: es como un cartero que lleva todas las cartas en un saco en lugar de hacer un viaje por carta. Se nota sobre todo con tráfico UDP (juego en remoto, vídeo, webs que van por QUIC) y en que el servidor gasta menos CPU. Con una fibra normal la diferencia es pequeña, pero no tiene ningún inconveniente.

Instala `ethtool` y mira cómo está:

```bash
apt install -y ethtool
ethtool -k eth0 | grep -E 'rx-udp-gro-forwarding|rx-gro-list'
```

Si sale `rx-udp-gro-forwarding: off`, hace falta el ajuste. Como este cambio se pierde al reiniciar, lo metemos en un pequeño servicio que lo vuelve a aplicar en cada arranque. **Copia el bloque entero, desde `cat` hasta `EOF`:**

```bash
cat > /etc/systemd/system/tailscale-ethtool.service <<'EOF'
[Unit]
Description=Tailscale UDP GRO Forwarding Fix
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStartPre=/bin/sleep 5
ExecStart=/sbin/ethtool -K eth0 rx-udp-gro-forwarding on rx-gro-list off
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
EOF
```

Comprueba que el archivo ha quedado bien:

```bash
cat /etc/systemd/system/tailscale-ethtool.service
```

Actívalo y vuelve a mirar:

```bash
systemctl daemon-reload && systemctl enable --now tailscale-ethtool.service
ethtool -k eth0 | grep -E 'rx-udp-gro-forwarding|rx-gro-list'
```

Ahora tiene que salir `rx-udp-gro-forwarding: on` y `rx-gro-list: off`. Para ver que el servicio está bien: `systemctl status tailscale-ethtool.service --no-pager` tiene que decir `active (exited)`.

Si en tu equipo la tarjeta no se llama `eth0` (pasa en máquinas virtuales y en algunas Raspberry), mira su nombre con `ip route get 8.8.8.8`: es lo que va después de `dev`. Cámbialo en las dos líneas de `ethtool`.

## 10. Comprobar que funciona

En la consola del contenedor:

```bash
tailscale status
```

Tiene que salir tu contenedor con `offers exit node`.

Y desde el móvil, fuera de casa:

1. Instala la app de **Tailscale** e inicia sesión con la **misma cuenta**.
2. Quita el wifi y quédate con los datos móviles.
3. **Puente a casa:** abre en el navegador una IP de tu casa, por ejemplo Proxmox en `https://192.168.0.240:8006`. Si entra, funciona.
4. **Exit node:** en la app, elige tu contenedor como exit node y abre una web de «cuál es mi IP». Tiene que salir la IP de tu casa.

El exit node actívalo solo cuando lo necesites: mientras está puesto, todo tu internet pasa por casa y depende de la subida de tu fibra. Para entrar a la red de casa no hace falta, eso funciona siempre.

## Todos los comandos seguidos

```bash
# Actualizar Debian e instalar curl
apt update && apt full-upgrade -y
apt install -y curl

# Instalar Tailscale
curl -fsSL https://tailscale.com/install.sh | sh

# Activar el reenvío de IP
echo 'net.ipv4.ip_forward = 1' | tee -a /etc/sysctl.d/99-tailscale.conf
echo 'net.ipv6.conf.all.forwarding = 1' | tee -a /etc/sysctl.d/99-tailscale.conf
sysctl -p /etc/sysctl.d/99-tailscale.conf

# Conectar, anunciar la red de casa y ofrecerse como exit node
# (cambia 192.168.0.0/24 por tu red)
tailscale up --advertise-routes=192.168.0.0/24 --advertise-exit-node

# Ajuste de rendimiento (UDP GRO)
apt install -y ethtool
cat > /etc/systemd/system/tailscale-ethtool.service <<'EOF'
[Unit]
Description=Tailscale UDP GRO Forwarding Fix
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStartPre=/bin/sleep 5
ExecStart=/sbin/ethtool -K eth0 rx-udp-gro-forwarding on rx-gro-list off
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload && systemctl enable --now tailscale-ethtool.service
ethtool -k eth0 | grep -E 'rx-udp-gro-forwarding|rx-gro-list'
```

Después de `tailscale up`, no olvides el **paso 8**: aprobar la red y el exit node en el panel.

## Para saber más

- [Documentación de Tailscale sobre rendimiento](https://tailscale.com/kb/1320/performance-best-practices), donde explican el ajuste de UDP GRO.
- [Tailscale desde 0 en 2026](https://www.youtube.com/watch?v=BrUuhLjVpyU), el vídeo de Jonatan Castro, para profundizar en DNS internos y la VPN que se activa sola al salir de casa.
