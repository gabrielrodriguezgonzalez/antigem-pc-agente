---
name: AntiGem en el PC por USB
description: Usar AntiGem desde el PC con una ventana de escritorio conectada por el cable USB. Prepara el puente, comprueba el estado y resuelve problemas de conexión con las herramientas pc_*.
---

# AntiGem en el PC por USB

El agente, las sesiones, la memoria, las skills y los archivos siguen en el
teléfono. En el PC solo se abre una ventana con el chat (`AntiGemPC.exe`).

## Cuándo usar esta skill

- El usuario quiere usar AntiGem desde el PC con el cable USB.
- La ventana del PC dice que no encuentra el teléfono, que falta la clave o que
  el servidor no responde.
- Hay que comprobar si el puente USB está listo.

## Flujo normal

1. Llama a `pc_preparar`. Escribe/refresca el puente con el puerto y la clave
   del servidor que corre en el teléfono.
2. Dile al usuario:
   - Conecta el cable USB y acepta «Permitir depuración USB».
   - Abre `AntiGemPC.exe` en el PC.
   - Espera a que la ventana diga «Conectado».
3. Si el usuario dice que no conecta, llama a `pc_estado`.
4. Si sigue sin conectar, llama a `pc_diagnostico` y revisa:
   - ¿El servidor responde? Si no, pide cerrar y abrir AntiGem y repetir
     `pc_preparar`.
   - ¿El cable y la depuración USB están bien?
   - ¿El archivo `/sdcard/antiGem/pc/puente.json` existe?
5. Para dejar de compartir el acceso, `pc_retirar` (solo con permiso).

## Reglas

- **No** uses `pc_retirar` sin permiso explícito del usuario: borra el acceso
  del PC hasta el siguiente `pc_preparar`.
- El puente contiene la clave local del servidor de AntiGem. Es solo para un
  teléfono personal; no lo compartas ni lo subas a ningún sitio.
- No hace falta Wi-Fi ni abrir puertos: todo va por `adb forward` sobre el
  cable USB.
- Si el chat del PC muestra un error de credencial del modelo (401/429), no es
  un problema del puente: pide elegir otro modelo en la lista de la ventana o
  crear la conversación de nuevo (la ventana copia el modelo que ya funcionaba).

## Cómo funciona por dentro

- El MCP del puente corre con AntiGem y mantiene un motor HTTP local en
  `127.0.0.1` (puerto anotado como `motor_puerto` en el puente).
- Este plugin habla con ese motor para preparar y diagnosticar el puente.
- `AntiGemPC.exe` lee el puente por `adb shell cat` y crea el reenvío
  `adb forward` al puerto del servidor.

## Descarga del programa

<https://github.com/gabrielrodriguezgonzalez/antigem-pc-agente/releases/latest>
