package com.autodiag.pro.work

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.pm.ServiceInfo
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.hilt.work.HiltWorker
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.ForegroundInfo
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import com.autodiag.pro.data.CaseRepository
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

/** Analyse complète SUR LE TÉLÉPHONE (moteur embarqué + IA configurées), progression réelle,
 *  poursuivie en arrière-plan avec une notification. */
@HiltWorker
class AnalysisWorker @AssistedInject constructor(
    @Assisted ctx: Context,
    @Assisted params: WorkerParameters,
    private val repo: CaseRepository,
) : CoroutineWorker(ctx, params) {

    override suspend fun doWork(): Result {
        val caseId = inputData.getString(KEY_CASE) ?: return Result.failure()
        val mode = inputData.getString(KEY_MODE) ?: "approfondi"
        runCatching { setForeground(foreground("Analyse en cours…")) }   // facultatif : l'analyse continue même si refusé
        val state = MutableStateFlow(0f to "Démarrage")
        return try {
            coroutineScope {
                val pub = launch { state.collect { (p, m) -> setProgress(workDataOf(KEY_PROGRESS to p, KEY_MESSAGE to m)) } }
                repo.analyze(caseId, mode) { p, m -> state.value = p to m }
                pub.cancel()
            }
            Result.success()
        } catch (e: Exception) {
            Result.failure(workDataOf(KEY_MESSAGE to (e.message ?: e.javaClass.simpleName)))
        }
    }

    override suspend fun getForegroundInfo() = foreground("Analyse en cours…")

    private fun foreground(text: String): ForegroundInfo {
        val nm = applicationContext.getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= 26) nm.createNotificationChannel(NotificationChannel(CHANNEL, "Analyses", NotificationManager.IMPORTANCE_LOW))
        val n = NotificationCompat.Builder(applicationContext, CHANNEL).setContentTitle("AutoDiag AI Pro").setContentText(text)
            .setSmallIcon(android.R.drawable.stat_sys_download).setOngoing(true).build()
        return if (Build.VERSION.SDK_INT >= 29) ForegroundInfo(42, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC) else ForegroundInfo(42, n)
    }

    companion object {
        private const val CHANNEL = "analysis"
        const val KEY_CASE = "case"; const val KEY_MODE = "mode"; const val KEY_PROGRESS = "progress"; const val KEY_MESSAGE = "message"
        fun uniqueName(caseId: String) = "analysis-$caseId"
        fun enqueue(ctx: Context, caseId: String, mode: String) {
            val req = OneTimeWorkRequestBuilder<AnalysisWorker>().setInputData(workDataOf(KEY_CASE to caseId, KEY_MODE to mode)).build()
            WorkManager.getInstance(ctx).enqueueUniqueWork(uniqueName(caseId), ExistingWorkPolicy.REPLACE, req)
        }
    }
}
