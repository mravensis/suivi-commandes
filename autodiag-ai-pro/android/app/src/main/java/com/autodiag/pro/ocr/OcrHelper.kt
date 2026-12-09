package com.autodiag.pro.ocr

import android.content.Context
import android.net.Uri
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.latin.TextRecognizerOptions
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/** OCR sur l'appareil (ML Kit) : lecture d'une capture d'écran de la valise ou d'une photo
 *  d'afficheur de multimètre. Le texte est toujours présenté au technicien pour relecture. */
object OcrHelper {
    suspend fun read(ctx: Context, uri: Uri): String = suspendCancellableCoroutine { cont ->
        val recognizer = TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS)
        recognizer.process(InputImage.fromFilePath(ctx, uri))
            .addOnSuccessListener { cont.resume(it.text) }
            .addOnFailureListener { cont.resumeWithException(it) }
            .addOnCompleteListener { recognizer.close() }
    }

    suspend fun read(bitmap: android.graphics.Bitmap): String = suspendCancellableCoroutine { cont ->
        val recognizer = TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS)
        recognizer.process(InputImage.fromBitmap(bitmap, 0))
            .addOnSuccessListener { cont.resume(it.text) }
            .addOnFailureListener { cont.resumeWithException(it) }
            .addOnCompleteListener { recognizer.close() }
    }

    private val NUMBER = Regex("[-+]?\\d+(?:[.,]\\d+)?")

    /** Premier nombre lu (ex. afficheur de multimètre) ; null si aucun. */
    fun firstNumber(text: String): Double? = NUMBER.find(text)?.value?.replace(',', '.')?.toDoubleOrNull()
}
