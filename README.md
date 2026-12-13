# AntiGem en el PC · USB

Una ventana de escritorio con el chat de **AntiGem**, conectada al teléfono por
el **cable USB**. El agente, las sesiones, la memoria, las skills y los
archivos siguen en el teléfono; el PC solo muestra la conversación y le manda
lo que escribes.

```
┌────────────────────────┐      cable USB       ┌───────────────────────────┐
│           PC           │ ───────────────────► │         Teléfono          │
│ AntiGemPC.exe          │   adb forward        │  AntiGem + OpenCode       │
│ ventana propia (chat)  │  127.0.0.1:15001 ──► │  127.0.0.1:<puerto>       │
└────────────────────────┘                      └───────────────────────────┘
```

No abre Edge ni Chrome: el chat vive **dentro de la ventana del programa**
(WebView2, el componente de Windows que ya usa Edge por dentro, pero sin
navegador a la vista). `adb` va incluido en el `.exe`.

## Descargar

- [AntiGemPC.exe (última versión)](https://github.com/gabrielrodriguezgonzalez/antigem-pc-agente/releases/latest)
- [AntiGemPC.exe en el repositorio](https://github.com/gabrielrodriguezgonzalez/antigem-pc-agente/raw/main/bin/AntiGemPC.exe)

## Cómo se usa

1. En el teléfono: **Ajustes → Opciones de desarrollador → Depuración USB**.
2. Conecta el cable y acepta **«Permitir depuración USB»**.
3. Abre **AntiGem** en el teléfono y empieza (o abre) una conversación. El
   plugin del puente deja listo el archivo que el PC necesita.
4. Abre **AntiGemPC.exe** en el PC.
5. Cuando la ventana diga **«Conectado»**, elige una conversación o crea una
   nueva y escribe.

La ventana también puede:

- **Despertar el teléfono** y mantener la pantalla encendida por USB mientras
  está conectado (`svc power stayon usb`), para que Android no congele AntiGem.
- **Abrir AntiGem en el teléfono** si se cerró.
- **Reconectar** si el cable se suelta.
- Mostrar un **diagnóstico** con el estado de adb, el puente y los puertos.
- Cambiar de **modelo** y de **agente** por conversación.
- **Detener** una respuesta en curso.

## Qué necesita el teléfono

El plugin **`antigem_pc_conector_v2`** (MCP) se encarga del puente. Expone:

| Herramienta      | Para qué sirve                                              |
| ---------------- | ----------------------------------------------------------- |
| `pc_preparar`    | Escribe/refresca el puente (puerto y clave) al abrir el PC. |
| `pc_estado`      | Comprueba si el puente y el servidor responden.             |
| `pc_diagnostico` | Informe para resolver problemas de conexión.                |
| `pc_retirar`     | Borra el puente y deja de compartir el acceso.              |

El puente es un archivo pequeño:

```
/sdcard/antiGem/pc/puente.json
{ "version": 3, "host": "127.0.0.1", "puerto": 41501, "clave": "…" }
```

Contiene la clave del servidor local de AntiGem. Cualquier app con acceso al
almacenamiento compartido puede leerlo, así que úsalo solo en un teléfono
personal y borra el archivo con `pc_retirar` cuando no lo necesites.

## En el PC

- Python 3.10+ y Windows 10/11 con **WebView2** (viene con Windows; si falta,
  el programa muestra el enlace de instalación).
- `adb` dentro del ejecutable: no hay que instalar Platform Tools.
- Sin permisos de administrador.
- Configuración y registro en `%APPDATA%\AntiGemPC\`:
  - `config.json` — última clave y puertos usados.
  - `conexion.log` — registro de conexión.

## Compilar

El repositorio incluye un flujo de GitHub Actions que compila el `.exe` en
Windows y lo publica como artefacto y en `bin/AntiGemPC.exe`:

```bash
git push origin main
```

También se puede compilar a mano en un PC con Windows:

```powershell
pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --clean --onefile --windowed --name AntiGemPC `
  --add-data "bin/adb;adb" --add-data "ui;ui" `
  --hidden-import clr --collect-submodules webview --collect-data webview main.py
```

## Problemas frecuentes

| Síntoma | Qué hacer |
| --- | --- |
| «No hay ningún teléfono conectado» | Revisa el cable, la Depuración USB y acepta el aviso en el teléfono. |
| «Falta autorizar la depuración USB» | Desbloquea el teléfono y acepta «Permitir depuración USB». |
| «No encontré el servidor de AntiGem» | Abre AntiGem y una conversación; en el agente ejecuta `pc_preparar`. |
| «El servidor rechazó la clave» | Ejecuta `pc_preparar` en AntiGem y pulsa Reconectar. |
| La ventana no abre | Instala WebView2: <https://go.microsoft.com/fwlink/p/?LinkId=2124703> |
| El chat no envía | Comprueba que la ventana dice «Conectado» y que el teléfono no está bloqueado. |
