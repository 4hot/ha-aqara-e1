# Aqara E1 releases

## English

**GitLab and GitHub must use the same release version.** The only source of the version is `custom_components/aqara_e1/manifest.json`. Both repositories use the tag `v<version>` and the installation file `aqara-e1-<version>.zip`. Never restart numbering on import or create a separate GitHub version.

1. For a new release, set the version once in the manifest, add bilingual notes in `releases/v<version>.md` and update the download names in both guides and the README.
2. Run the tests on the extracted installation ZIP. Both CI configurations verify the tag against the manifest and check the download names and notes.
3. Run `python3 scripts/release.py` after the build. It checks the tested ZIP, writes a clean source snapshot with PNG screenshots and generates `SHA256SUMS`. The source snapshot excludes private GitLab history and runner configuration.
4. Use the same tag, notes and tested installation ZIP for both releases. Check the SHA-256 digest on each host. The workflows build artifacts only. Publication is a separate step.

Before submitting to the [HACS catalog](https://www.hacs.xyz/docs/publish/include/), run **HACS Action** and **Hassfest** on the public repository without disabling any checks. Publish a new release after both pass. Include links to the two successful checks and that release in the submission. Set the repository description and topics on GitHub. The export includes the MIT license and both workflows.

## Русский

**Версия релиза на GitLab и GitHub всегда одинакова.** Единственный источник версии — `custom_components/aqara_e1/manifest.json`. На обеих площадках используйте тег `v<версия>` и установочный архив `aqara-e1-<версия>.zip`. При импорте в GitHub сохраняйте нумерацию GitLab.

1. Для следующего релиза измените версию в манифесте, добавьте двуязычное описание в `releases/v<версия>.md` и обновите имена файлов в README и обоих руководствах.
2. Проверяйте интеграцию из распакованного установочного ZIP. Обе конфигурации CI сверяют тег с манифестом и проверяют описание и имена файлов.
3. После сборки выполните `python3 scripts/release.py`. Скрипт проверит протестированный ZIP, подготовит исходники с PNG-скриншотами без приватной истории и конфигурации GitLab Runner и запишет контрольные суммы в `SHA256SUMS`.
4. Используйте на обеих площадках один тег, один текст релиза и один проверенный установочный архив. Сравните SHA-256. Сборка готовит файлы, публикация выполняется отдельно.

Перед подачей заявки в [каталог HACS](https://www.hacs.xyz/docs/publish/include/) запустите **HACS Action** и **Hassfest** в публичном репозитории со всеми проверками. Выпустите новый релиз после успешного прохождения обеих проверок. В заявку добавьте ссылки на два успешных запуска и этот релиз. Заполните описание и темы репозитория на GitHub. Экспорт включает лицензию MIT и оба файла GitHub Actions.

## Beta

### English

Use `beta` for testing and keep `main` on the stable release. Each repository has its own history. On GitHub commit only the reviewed public export, use signed commits and verify the **Verified** badge. Compare the installation ZIP's SHA-256 on both hosts.

1. For a test build, set the manifest version to `X.Y.Z-beta.N`. Start at 1 and increment N for each new test build of the same version. Add matching English and Russian notes in `releases/vX.Y.Z-beta.N.md`, including the exact ZIP filename. Leave the stable installation links intact.
2. Wait for the `beta` pipeline on GitLab and both [GitHub workflows](https://github.com/4hot/ha-aqara-e1/actions?query=branch%3Abeta). Download the artifact from GitLab's **package** job or GitHub's **Test and package Aqara E1** run. Check the commit, the inner ZIP against `SHA256SUMS` and the manifest version. CI creates files only. A beta build needs no tag or release.
3. Back up the test instance. Unpack only the inner `aqara-e1-X.Y.Z-beta.N.zip` into the Home Assistant configuration directory and restart. Beta and stable share the same integration domain and cannot run side by side in one instance. To roll back, restore the backup or reinstall the [stable ZIP](https://github.com/4hot/ha-aqara-e1/releases/latest) and restart.
4. To prepare a stable release, create a release branch from the tested revision, set the plain `X.Y.Z` version, and update notes and installation links. Run CI before merging into `main`. CI rejects beta versions in builds targeting `main`. Publish separately after verifying both stable packages.

### Русский

Ветка `beta` предназначена для тестирования, в `main` остаётся стабильная версия. У GitLab и GitHub разная история. В GitHub переносите только проверенный публичный экспорт, подписывайте коммиты и проверяйте отметку **Verified**. Сравнивайте SHA-256 установочных архивов обеих площадок.

1. Задайте в манифесте версию `X.Y.Z-beta.N`. Начните с 1 и увеличивайте N для каждой следующей тестовой сборки этой версии. В `releases/vX.Y.Z-beta.N.md` добавьте описание на английском и русском и точное имя ZIP. Сохраните ссылки на стабильную установку.
2. Дождитесь успешных проверок ветки `beta` в GitLab и [GitHub Actions](https://github.com/4hot/ha-aqara-e1/actions?query=branch%3Abeta). Скачайте артефакт задания **package** в GitLab или запуска **Test and package Aqara E1** в GitHub. Проверьте коммит, контрольную сумму вложенного ZIP по `SHA256SUMS` и версию в манифесте. CI только собирает файлы. Создавать тег или релиз для тестирования не требуется.
3. Сделайте резервную копию тестовой установки. Распакуйте только вложенный `aqara-e1-X.Y.Z-beta.N.zip` в каталог конфигурации Home Assistant и перезапустите HA. У стабильной и тестовой версий общий домен интеграции, поэтому они не могут работать одновременно в одном экземпляре HA. Для возврата восстановите копию или переустановите [стабильный ZIP](https://github.com/4hot/ha-aqara-e1/releases/latest) и перезапустите HA.
4. Для подготовки стабильного релиза создайте отдельную ветку от проверенного коммита, укажите версию `X.Y.Z`, обновите описание и ссылки на установку. Проверьте сборку до слияния в `main`. CI отклоняет бета-версии при сборке для `main`. Публикация выполняется отдельно после сверки стабильных архивов.

## Local build / Локальная сборка

Use Python 3.14.2+ in the 3.14 series and Node.js 22.17+ on Linux. Для локальной проверки в Linux нужны Python 3.14 начиная с 3.14.2 и Node.js 22.17 или новее.

```sh
python3.14 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-test.txt
python -m unittest discover -s scripts -p 'test_*.py'
python scripts/build.py
python -m zipfile -e dist/aqara-e1-*.zip .install-test
cp -R pyproject.toml tests .install-test/
npm ci --prefix browser_tests --ignore-scripts --no-audit --no-fund
(cd .install-test && python -m pytest -q && node --test ../browser_tests/*.test.mjs)
python scripts/release.py
(cd dist && sha256sum -c SHA256SUMS)
```
