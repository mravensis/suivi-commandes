-keepattributes *Annotation*, InnerClasses, Signature
-keep,includedescriptorclasses class com.autodiag.pro.**$$serializer { *; }
-keepclassmembers class com.autodiag.pro.** { *** Companion; }
-keep class com.google.android.filament.** { *; }
-dontwarn org.slf4j.**

# PdfBox-Android : décodeur JPEG2000 optionnel non inclus.
-dontwarn com.gemalto.jp2.**
# Réflexion « AnnotatedType » : uniquement pour les sorties structurées du SDK, non utilisées ici.
-dontwarn java.lang.reflect.AnnotatedType
-dontwarn java.lang.reflect.AnnotatedParameterizedType
-keep class com.tom_roush.pdfbox.** { *; }
-keep class com.tom_roush.fontbox.** { *; }
# SDK Anthropic (Jackson, réflexion sur les classes du modèle).
-keep class com.anthropic.** { *; }
-keep class com.fasterxml.jackson.** { *; }
-keepattributes RuntimeVisibleAnnotations, RuntimeVisibleParameterAnnotations, EnclosingMethod
-dontwarn java.beans.**
-dontwarn com.fasterxml.jackson.databind.ext.**
