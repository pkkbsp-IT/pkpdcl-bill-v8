[app]
title = PKPDCL Bill Calculator
package.name = pkpdclbilling
package.domain = org.pkpdcl

source.dir = .
source.include_exts = py,png,jpg,kv,atlas

version = 8.0

requirements = python3,kivy==2.3.0,pillow,qrcode,pyjnius,reportlab

orientation = portrait
fullscreen = 0

android.permissions = INTERNET,CAMERA,ACCESS_FINE_LOCATION,ACCESS_COARSE_LOCATION,READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE

android.api = 34
android.minapi = 23
android.ndk = 25b
android.accept_sdk_license = True
android.archs = arm64-v8a

icon.filename = %(source.dir)s/pkpdcl_logo.png

[buildozer]
log_level = 2
warn_on_root = 1
