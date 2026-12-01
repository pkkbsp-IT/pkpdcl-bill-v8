[app]

# (str) Title of your application
title = PKPDCL Bill Calculator

# (str) Package name
package.name = pkpdclbilling

# (str) Package domain (needed for android/ios packaging)
package.domain = org.pkpdcl

# (str) Source code where the main.py live
source.dir = .

# (list) Source files to include (let empty to include all the files)
source.include_exts = py,png,jpg,kv,atlas,xlsx,ttf

# (str) Application versioning (method 1)
version = 0.8

# (list) Application requirements
# comma separated e.g. requirements = sqlite3,kivy
requirements = python3,kivy==2.3.1,cython==3.0.11,pillow,qrcode,pyjnius

# (str) Custom source folders for requirements
# Sets custom sourcefolders for requirements with a comma separated list
# requirements.source.kivy = ../../kivy

# (str) Garden requirements
#garden_requirements =

# (str) Presplash of the application
#presplash.filename = %(source.dir)s/data/presplash.png

# (str) Icon of the application
#icon.filename = %(source.dir)s/data/icon.png

# (list) Supported orientations
# Valid options are: landscape, portrait, portrait-reverse or landscape-reverse
orientation = portrait

# (list) List of service to declare
#services = NAME:ENTRY_POINT_TO_PY,NAME2:ENTRY_POINT_TO_PY2

#
# OSX Specific
#

#
# Android specific
#

# (bool) Indicate if the application should be fullscreen or not
fullscreen = 0

# (string) Presplash background color (for android presplash)
#presplash.color = #FFFFFF

# (list) Permissions
android.permissions = INTERNET,WRITE_EXTERNAL_STORAGE,READ_EXTERNAL_STORAGE

# (int) Target Android API, should be as high as possible.
android.api = 34

# (int) Minimum API your APK / AAB will support.
android.minapi = 28

# (int) Android SDK version to use
#android.sdk = 20

# (str) Android NDK version to use
android.ndk = 25b

# (str) python-for-android branch to use
p4a.branch = develop
