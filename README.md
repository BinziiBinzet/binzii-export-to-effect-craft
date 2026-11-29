# Binzii Export To Effect Craft

> Forked from [SQULS/io-export-after-effects-2.9](https://github.com/SQULS/io-export-after-effects-2.9) and modified for **EffectCraft** compatibility and newer Blender versions.

This add-on is a modified version of the [io-export-after-effects-2.9](https://github.com/SQULS/io-export-after-effects-2.9) exporter (originally based on Bartek Skorupa & Les Fées Spéciales's After Effects exporter), tailored to work smoothly with **EffectCraft** and Blender 4.2+.

## What's Changed in This Fork

- **EffectCraft Compatibility:** Removed `.source.name` assignment on Null layers (`TypeError: cannot convert 'null' or 'undefined' to object`) and added automatic viewer opening (`openInViewer()`) so the generated composition opens right away.
- **Custom Output Settings in Export Panel:**
  - **Comp Name:** Automatically defaults to the current `.blend` file name (or `BlendCam` if the file is unsaved) and can be customized directly in the export sidebar.
  - **Folder Name:** Automatically organizes the exported composition and its `_layers` folder inside a parent project folder (defaults to `CAM`).
- **No Blocking `prompt()` Dialog:** Uses the composition and folder names configured during export so the script runs cleanly in EffectCraft without dialog interruptions.

## Usage

1. Install and enable the add-on in Blender (**Edit > Preferences > Add-ons**).
2. Select the objects and camera you wish to export, then go to **File > Export > Adobe After Effects (.jsx)**.
3. In the right-hand export sidebar under **Output**, set your **Comp Name** and **Folder Name** (defaults to `CAM`), then save the `.jsx` file.
4. Open **EffectCraft**.
5. Run the exported `.jsx` script via **File > Scripts > Run Script File** (or paste/run it in the script console).
6. Check the **Project** panel—your composition and `_layers` folder will be created inside the specified folder with matching camera and null motion.

---

## Original Notes (Updating from Blender 2.6 to 2.9)

Several changes to the Blender API occurred between these versions. The upstream repository introduced fixes in order to run in newer versions of Blender.

### Fixes

#### Matrix multiplication

Blender has adjusted its mathutils module, replacing the asterisk `*` with the at symbol `@`, aka the PEP 465 binary operator, for multiplying matrices with vectors.

```python
matrix = Matrix.Translation(cam.matrix_basis.copy() @ track.bundle)
