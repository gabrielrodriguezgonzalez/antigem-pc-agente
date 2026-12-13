# AntiGem en el PC · USB

Abre en el PC la **interfaz de AntiGem que se ejecuta en el teléfono**, usando
el **cable USB**. El agente, las sesiones, la memoria, las skills y los
archivos siguen en el teléfono; el PC solo muestra la pantalla y recibe el
teclado.

```
┌──────────────┐    cable USB     ┌───────────────────────────┐
│     PC       │ ───────────────► │         Teléfono          │
│ Edge/Chrome  │  adb forward     │  AntiGem + su conector    │
│ 127.0.0.1:4097 ◄─────────────── │  127.0.0.1:4097           │
└──────────────┘                  └───────────────────────────┘
```

`adb forward tcp:4097 tcp:4097` hace que el puerto 4097 **del PC** llegue al
puerto 4097 **del teléfono**. El conector del teléfono publica la interfaz de
OpenCode que AntiGem ya trae dentro.

## Descargar

- [AntiGemPC.exe (última versión)](https://github.com/gabrielrodriguezgonzalez/antigem-pc-agente/releases/latest)
- [AntiGemPC.exe en el repositorio](https://github.com/gabrielrodriguezgonzalez/antigem-pc-agente/raw/main/bin/AntiGemPC.exe)

## Qué hace la ventana

- **Conectar**: busca el teléfono por USB, crea el reenvío y comprueba que el
  conector de AntiGem responde.
- **Clave**: la clave de 8 caracteres del conector; se guarda en el PC y entra
  sola en la interfaz.
- **Abrir AntiGem**: abre (o vuelve a abrir) la interfaz en una ventana de
  Edge/Chrome en modo aplicación.
- **Abrir en el teléfono**: trae AntiGem al frente en el teléfono.
- **Estado**: teléfono, enlace USB, conector y ventana.
- **Diagnóstico** y registro en vivo.
- Se reconecta sola si el cable se suelta y se vuelve a conectar.

`adb` va **incluido dentro del `.exe`**: no hay que instalar nada en el PC ni
descargar las Platform Tools. No pide permisos de administrador.

## Requisitos en el teléfono

1. **Depuración USB** activada:
   Ajustes → Información del teléfono → tocar 7 veces «Número de compilación»;
   luego Opciones de desarrollador → Depuración USB.
2. Conectar el cable y aceptar «¿Permitir depuración USB?».
3. **Conector de AntiGem activo**: si instalaste su arranque automático
   (`bash instalar-mcp.sh`), arranca solo al abrir AntiGem. Si no, en
   AntiGem → Terminal:

   ```bash
   cd storage/downloads/proyecto
   bash iniciar.sh
   ```

## Uso

1. Abre `AntiGemPC.exe` en Windows (se conecta solo al arrancar).
2. Si es la primera vez, escribe la **clave** que muestra el conector en el
   teléfono y pulsa **Guardar**.
3. Pulsa **Conectar**. La ventana de AntiGem se abre sola.
4. Si el conector no responde, pulsa **Abrir en el teléfono**, espera unos
   segundos y vuelve a **Conectar**.

El enlace USB es estable: la dirección del PC siempre es
`http://127.0.0.1:<puerto>` (normalmente 4097).

## Notas

- Los datos de la app (config, registro y perfil del navegador) se guardan en
  `%APPDATA%\AntiGemPC`.
- La clave se guarda en `config.json` de esa carpeta y solo protege el acceso
  al conector; el tráfico no sale de `127.0.0.1`.
- La ventana usa un perfil propio de Edge/Chrome, separado del navegador
  normal, para conservar la sesión del conector.

## Problemas frecuentes

| Síntoma | Solución |
| --- | --- |
| «falta autorizar la depuración USB» | Acepta el aviso en el teléfono; si no aparece, desconecta y reconecta el cable. |
| «no hay ningún teléfono conectado» | Usa un cable de datos, no solo de carga, y revisa que adb lo vea con **Diagnóstico**. |
| «el conector no responde» | Abre AntiGem en el teléfono; si no arranca solo, ejecuta `bash iniciar.sh`. |
| «la clave no es correcta» | Copia la clave actual del conector; cámbiala y pulsa Guardar. |
| El teléfono cambia de puerto | El programa lo busca solo entre 4097, 4096, 4098 y 5000. |
| No se abre la ventana | Pulsa **Navegador** para abrir la dirección en el navegador predeterminado. |

## Compilar el .exe

GitHub Actions compila con PyInstaller e incluye `adb.exe` y sus DLL:

```bash
gh workflow run build-exe.yml
```

El artefacto `AntiGemPC-windows` contiene `AntiGemPC.exe`.

## Historial

- **v2.0.0** — la interfaz de AntiGem se muestra en el PC por USB
  (`adb forward`). El agente sigue en el teléfono.
- **v1.0.1** — `adb` incluido en el ejecutable y errores de descarga claros.
- **v1.0.0** — primera versión (movía el agente al PC; reemplazada).
