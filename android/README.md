# Pico Assistant — Android app

Controls the Pico through the server agent (never talks to the Pico directly):
live stats and alerts, mode/theme/page, alert limits and watch lists, Pico WiFi
setup, and the list of paired phones.

## Pairing

1. Server: `python service/pico_setup.py pair` shows a one-time QR (120 s, single
   use). It is also drawn on the Pico screen when the agent runs with `PICO_QR=1`
   and the QR firmware is installed. The agent needs `PUBLIC_URL` set to the address
   this phone can reach (your domain or Tailscale name).
2. App: scan it. The app trades the code for its own token and keeps it, with the
   server address, in Keystore-backed `EncryptedSharedPreferences`.
3. Revoke a phone from the **기기** tab or with `pico_setup.py revoke <id>`; the
   app then falls back to the pairing screen.

The app warns when the address is plain `http://`; use https (reverse proxy or
`tailscale serve`) outside a trusted LAN.

## Build

Needs the Android SDK (`local.properties` with `sdk.dir`, not committed) and a JDK.

```bash
cd android
./gradlew :app:testDebugUnitTest :app:assembleDebug   # app/build/outputs/apk/debug/app-debug.apk
./gradlew installDebug                                # to a connected phone
```

The QR scanner is Google Play services' code scanner (no camera permission needed),
so the phone needs Google Play services.
