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
- **Copiar** cualquier mensaje (y los bloques de código) con un clic.
- **Editar** un mensaje tuyo y reenviarlo: el teléfono descarta lo posterior y
  responde otra vez desde ese punto.
- **Regenerar** una respuesta, también desde el aviso de error del modelo, sin
  volver a escribir el mensaje.

## Qué necesita el teléfono

### 1. El plugin «AntiGem en el PC»

Descarga **[antigem-pc-1.0.0.zip](https://github.com/gabrielrodriguezgonzalez/antigem-pc-agente/raw/main/plugin/antigem-pc-1.0.0.zip)**
y en el teléfono:

1. AntiGem → **Ajustes → Plugins → Instalar** y elige el ZIP.
2. Activa **AntiGem en el PC**.
3. AntiGem → **Ajustes → MCP → Custom AntiGem Plugin MCP** y elige
   **AntiGem en el PC**. Así el agente tiene las herramientas `pc_*` y la guía
   de uso (`/plu:antigem-pc:antigem_pc`).

El plugin trae la skill y las herramientas:

| Herramienta      | Para qué sirve                                              |
| ---------------- | ----------------------------------------------------------- |
| `pc_preparar`    | Escribe/refresca el puente (puerto y clave) al abrir el PC. |
| `pc_estado`      | Comprueba si el puente y el servidor responden.             |
| `pc_diagnostico` | Informe para resolver problemas de conexión.                |
| `pc_retirar`     | Borra el puente y deja de compartir el acceso.              |

### 2. El motor del puente (MCP)

El plugin necesita un pequeño proceso que sí puede leer el teléfono y escribir
el puente. Regístralo una vez como MCP local en AntiGem (Ajustes → MCP → añadir
servidor local):

```json
{
  "antigem_pc_conector": {
    "type": "local",
    "command": [
      "node",
      "/ruta/al/repositorio/telefono/mcp-conector.mjs"
    ]
  }
}
```

Copia `telefono/mcp-conector.mjs` y `telefono/puente.mjs` a una carpeta fija del
teléfono y ajusta la ruta. El motor arranca con AntiGem, refresca el puente solo
y atiende al plugin por `127.0.0.1`.

El puente es un archivo pequeño:

```
/sdcard/antiGem/pc/puente.json
{
  "version": 3,
  "host": "127.0.0.1",
  "puerto": 40743,
  "clave": "…",
  "motor_puerto": 47321
}
```

`puerto` y `clave` son del servidor de AntiGem; `motor_puerto` es del motor que
usa el plugin. Contiene la clave del servidor local de AntiGem. Cualquier app
con acceso al almacenamiento compartido puede leerlo, así que úsalo solo en un
teléfono personal y borra el archivo con `pc_retirar` cuando no lo necesites.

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
  --hidden-import clr --collect-all webview --collect-all clr_loader main.py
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
