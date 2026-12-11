Optional: stop feature pushes from rebuilding the APK/exe. In .github/workflows/build.yml replace
  on: [push, workflow_dispatch]
with
  on:
    push:
      paths-ignore: ["PhoneDeck-PC/pages/**","PhoneDeck-PC/plugins/**","PhoneDeck-PC/ext/**","PhoneDeck-PC/features.json","PhoneDeck-PC/buttons.json","**.md"]
    workflow_dispatch:
