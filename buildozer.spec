[app]

title = PKPDCL Bill Calculator
package.name = pkpdclbilling
package.domain = org.pkpdcl

source.dir = .
source.include_exts = py,png,jpg,kv,atlas,xlsx,ttf
version = 0.8

requirements = python3==3.11.10,hostpython3==3.11.10,kivy==2.3.0,cython==3.0.11,pillow==10.4.0,qrcode,pyjnius

orientation = portrait
fullscreen = 0

android.permissions = INTERNET,WRITE_EXTERNAL_STORAGE,READ_EXTERNAL_STORAGE,CAMERA,ACCESS_FINE_LOCATION,ACCESS_COARSE_LOCATION
android.api = 34
android.minapi = 28
android.ndk = 28c
android.archs = arm64-v8a

p4a.branch = master
