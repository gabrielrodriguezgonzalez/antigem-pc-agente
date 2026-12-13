# AntiGem PC · Agente por USB

## Descargar

- [AntiGemPC.exe (Release v1.0.0)](https://github.com/gabrielrodriguezgonzalez/antigem-pc-agente/releases/latest)
- [AntiGemPC.exe en el repositorio](https://github.com/gabrielrodriguezgonzalez/antigem-pc-agente/raw/main/bin/AntiGemPC.exe)

Ventana para Windows que **mueve el agente al PC**: ejecuta OpenCode en el
ordenador y conecta el teléfono por el **cable USB** con `adb reverse`. Los
modelos, la terminal, los archivos y las sesiones viven en el PC; el teléfono
solo abre la interfaz en su navegador.

```
┌──────────────┐   cable USB   ┌───────────────────────────┐
│   Teléfono   │ ────────────► │            PC             │
│  navegador   │  adb reverse  │  opencode serve :4096     │
│ 127.0.0.1:4096 ◄──────────── │  127.0.0.1:4096           │
└──────────────┘               └───────────────────────────┘
```

`adb reverse tcp:4096 tcp:4096` hace que el puerto 4096 **del teléfono**
llegue al puerto 4096 **del PC**. Por eso el PC puede escuchar solo en
`127.0.0.1` y nada queda expuesto a la red Wi-Fi.

## Qué hace la ventana

- **Elegir carpeta**: dónde se crean los proyectos y archivos del agente.
- **Iniciar / Detener**: arranca y para el servidor del PC.
- **Estado**: servidor, teléfono detectado y enlace USB.
- **Enlace de emparejamiento + QR**: se abre en el teléfono y entra directo,
  sin escribir contraseñas.
- **Diagnóstico** y registro en vivo.
- La primera vez descarga OpenCode (~130 MB) si no está en el PC. `adb` ya va
  incluido dentro del ejecutable; no descarga las Platform Tools.

## Requisitos en el teléfono (una sola vez)

1. Ajustes → Información del teléfono → tocar 7 veces «Número de compilación».
2. Opciones de desarrollador → activar **Depuración USB**.
3. Conectar el cable y aceptar el aviso «¿Permitir depuración USB?».

AntiGem ya trae `adb` en el teléfono, pero el reenvío lo crea el PC.

## Uso

1. Abre `AntiGemPC.exe` en Windows.
2. Elige la carpeta de trabajo y pulsa **Iniciar**.
3. Conecta el teléfono por USB y acepta la depuración si aparece el aviso.
4. Cuando el estado diga **Enlace USB: activo**, escanea el QR con la cámara
   o copia el enlace y ábrelo en el navegador del teléfono.

El enlace caduca a los 5 minutos; usa **Nuevo enlace** para generar otro.

## Notas

- Los datos de la app (config, registro y OpenCode descargado) se guardan
  en `%APPDATA%\AntiGemPC`.
- El servidor usa una contraseña aleatoria guardada en `config.json` y solo
  escucha en `127.0.0.1`.
- Para usar los modelos del PC, configura los proveedores dentro de la interfaz
  de OpenCode una vez conectado.
- Si el teléfono no aparece: revisa el cable (debe permitir datos), vuelve a
  aceptar la depuración USB y pulsa **Diagnóstico**.

## Compilar el .exe

El ejecutable se genera con GitHub Actions (PyInstaller):

```bash
gh workflow run build-exe.yml
```

El artefacto `AntiGemPC-windows` contiene `AntiGemPC.exe`.

## Historial

- **v1.0.1** — `adb` incluido dentro del ejecutable (la descarga de Google
  devolvía 404) y mensajes de error de descarga con la causa real.
- **v1.0.0** — primera versión.
