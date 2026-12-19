# Courier Android app

Приложение ходит на `https://sweet-chill.ge`.

## Перед сборкой

Положи `google-services.json` в `android/app/google-services.json`.

В Firebase Android-приложение должно быть зарегистрировано с package name `com.sweet_chill_ge.courier`.

Нужны JDK 17 и Android SDK. Если `java` не находится в `PATH`:

```bash
export JAVA_HOME=/Users/fippo/Library/Java/JavaVirtualMachines/jdk-17.0.2+8/Contents/Home
```

## Сборка

```bash
cd /Users/fippo/koding/tortobaza/android
./gradlew assembleDebug
```

APK появится здесь:

`android/app/build/outputs/apk/debug/app-debug.apk`

## Установка на телефон

```bash
adb install -r app/build/outputs/apk/debug/app-debug.apk
```
