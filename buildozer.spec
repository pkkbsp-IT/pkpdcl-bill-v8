[app]

title = PKPDCL Bill Calculator
package.name = pkpdclbilling
package.domain = org.pkpdcl

source.dir = .
source.include_exts = py,png,jpg,kv,atlas,xlsx,ttf
version = 0.8

requirements = python3,kivy==2.3.1,cython==3.0.11,pillow,qrcode,pyjnius

orientation = portrait
fullscreen = 0

android.permissions = INTERNET,WRITE_EXTERNAL_STORAGE,READ_EXTERNAL_STORAGE
android.api = 34
android.minapi = 28
android.ndk = 25b
android.archs = arm64-v8a,armeabi-v7a

p4a.branch = master
