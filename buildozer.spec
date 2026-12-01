[app]

# (str) Title of your application
title = PKPDCL Bill Calculator[span_2](start_span)[span_2](end_span)[span_3](start_span)[span_3](end_span)

# (str) Package name
package.name = pkpdclbilling[span_4](start_span)[span_4](end_span)[span_5](start_span)[span_5](end_span)

# (str) Package domain (needed for android/ios packaging)
package.domain = org.pkpdcl[span_6](start_span)[span_6](end_span)[span_7](start_span)[span_7](end_span)

# (str) Source code where the main.py live
source.dir = .[span_8](start_span)[span_8](end_span)[span_9](start_span)[span_9](end_span)

# (list) Source files to include (let empty to include all the files)
source.include_exts = py,png,jpg,kv,atlas,xlsx,ttf[span_10](start_span)[span_10](end_span)[span_11](start_span)[span_11](end_span)

# (str) Application versioning (method 1)
version = 0.8[span_12](start_span)[span_12](end_span)[span_13](start_span)[span_13](end_span)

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
orientation = portrait[span_14](start_span)[span_14](end_span)[span_15](start_span)[span_15](end_span)

# (list) List of service to declare
#services = NAME:ENTRY_POINT_TO_PY,NAME2:ENTRY_POINT_TO_PY2

#
# OSX Specific
#

#
# Android specific
#

# (bool) Indicate if the application should be fullscreen or not
fullscreen = 0[span_16](start_span)[span_16](end_span)[span_17](start_span)[span_17](end_span)

# (string) Presplash background color (for android presplash)
#presplash.color = #FFFFFF

# (list) Permissions
android.permissions = INTERNET,WRITE_EXTERNAL_STORAGE,READ_EXTERNAL_STORAGE[span_18](start_span)[span_18](end_span)[span_19](start_span)[span_19](end_span)

# (int) Target Android API, should be as high as possible.
android.api = 34[span_20](start_span)[span_20](end_span)[span_21](start_span)[span_21](end_span)

# (int) Minimum API your APK / AAB will support.
android.minapi = 28[span_22](start_span)[span_22](end_span)[span_23](start_span)[span_23](end_span)

# (int) Android SDK version to use
#android.sdk = 20

# (str) Android NDK version to use
android.ndk = 25b[span_24](start_span)[span_24](end_span)[span_25](start_span)[span_25](end_span)

# (str) python-for-android branch to use
p4a.branch = develop
