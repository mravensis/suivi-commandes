package com.autodiag.pro.ui.viewer

import android.annotation.SuppressLint
import android.view.Choreographer
import android.view.SurfaceView
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.viewinterop.AndroidView
import com.google.android.filament.EntityManager
import com.google.android.filament.LightManager
import com.google.android.filament.Skybox
import com.google.android.filament.utils.Manipulator
import com.google.android.filament.utils.ModelViewer
import com.google.android.filament.utils.Utils
import java.io.File
import java.nio.ByteBuffer

/** Vues prédéfinies : angle azimutal (theta) et élévation (phi) de la caméra orbitale. */
enum class CameraView(val label: String, val theta: Float, val phi: Float) {
    FRONT("Avant", 0f, 0.15f), REAR("Arrière", Math.PI.toFloat(), 0.15f),
    LEFT("Côté gauche", -(Math.PI / 2).toFloat(), 0.1f), RIGHT("Côté droit", (Math.PI / 2).toFloat(), 0.1f),
    TOP("Dessus", 0f, 1.45f), THREE_QUARTER("3/4 avant", (Math.PI / 4).toFloat(), 0.3f),
}

private object FilamentInit { val ready: Boolean by lazy { Utils.init(); true } }

/**
 * Visualiseur glTF binaire (GLB) basé sur Filament : rotation (1 doigt), zoom (pincement), déplacement (2 doigts).
 * Le modèle est fourni par l'utilisateur (fichier sous licence) — aucun modèle n'est inventé ni téléchargé.
 */
@SuppressLint("ClickableViewAccessibility")
@Composable
fun GlbViewer(file: File, view: CameraView, modifier: Modifier = Modifier, onError: (String) -> Unit = {}) {
    FilamentInit.ready
    val holder = remember { arrayOfNulls<ModelViewer>(1) }
    val manip = remember { arrayOfNulls<Manipulator>(1) }
    DisposableEffect(file) {
        val choreographer = Choreographer.getInstance()
        val callback = object : Choreographer.FrameCallback {
            override fun doFrame(frameTimeNanos: Long) {
                choreographer.postFrameCallback(this)
                holder[0]?.render(frameTimeNanos)
            }
        }
        choreographer.postFrameCallback(callback)
        onDispose { choreographer.removeFrameCallback(callback); holder[0]?.destroyModel() }
    }
    val base = remember { FloatArray(16) }
    LaunchedEffect(view, holder[0]) {
        // Vue prédéfinie : caméra remise en position d'origine puis rotation du modèle (racine glTF).
        val v = holder[0] ?: return@LaunchedEffect
        val root = v.asset?.root ?: return@LaunchedEffect
        manip[0]?.let { it.jumpToBookmark(it.getHomeBookmark()) }
        val tm = v.engine.transformManager
        val inst = tm.getInstance(root)
        val rot = FloatArray(16).also { android.opengl.Matrix.setIdentityM(it, 0) }
        android.opengl.Matrix.rotateM(rot, 0, Math.toDegrees(view.phi.toDouble()).toFloat(), 1f, 0f, 0f)
        android.opengl.Matrix.rotateM(rot, 0, Math.toDegrees(-view.theta.toDouble()).toFloat(), 0f, 1f, 0f)
        val out = FloatArray(16)
        android.opengl.Matrix.multiplyMM(out, 0, rot, 0, base, 0)
        tm.setTransform(inst, out)
    }
    AndroidView(modifier = modifier, factory = { ctx ->
        SurfaceView(ctx).also { sv ->
            val m = Manipulator.Builder().targetPosition(0f, 0f, 0f).orbitHomePosition(0f, 0.6f, 3.2f)
                .viewport(1, 1).zoomSpeed(0.05f).build(Manipulator.Mode.ORBIT)
            manip[0] = m
            val viewer = ModelViewer(sv, manipulator = m)
            holder[0] = viewer
            sv.setOnTouchListener(viewer)
            sv.addOnLayoutChangeListener { _, l, t, r, b, _, _, _, _ -> m.setViewport(r - l, b - t) }
            viewer.scene.skybox = Skybox.Builder().color(0.04f, 0.08f, 0.15f, 1f).build(viewer.engine)
            val sun = EntityManager.get().create()
            LightManager.Builder(LightManager.Type.DIRECTIONAL).color(1f, 1f, 0.98f).intensity(110_000f)
                .direction(0.3f, -1f, -0.6f).castShadows(false).build(viewer.engine, sun)
            viewer.scene.addEntity(sun)
            val fill = EntityManager.get().create()
            LightManager.Builder(LightManager.Type.DIRECTIONAL).color(0.75f, 0.85f, 1f).intensity(40_000f)
                .direction(-0.4f, -0.3f, 0.8f).build(viewer.engine, fill)
            viewer.scene.addEntity(fill)
            try {
                val bytes = file.readBytes()
                val buf = ByteBuffer.allocateDirect(bytes.size).put(bytes).also { it.rewind() }
                viewer.loadModelGlb(buf)
                viewer.transformToUnitCube()
                viewer.asset?.root?.let { r -> viewer.engine.transformManager.let { tm -> tm.getTransform(tm.getInstance(r), base) } }
            } catch (e: Exception) {
                onError("Modèle GLB illisible : ${e.message}")
            }
        }
    })
}
