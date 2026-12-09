package com.autodiag.pro.work

import android.content.Context
import androidx.hilt.work.HiltWorker
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import com.autodiag.pro.data.CaseRepository
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import kotlinx.coroutines.delay
import java.util.concurrent.TimeUnit

/** Lance l'analyse côté serveur et suit sa progression RÉELLE ; survit à la fermeture de l'app.
 *  Le backend sauvegarde l'état de l'orchestrateur : une reprise relance là où l'analyse s'est arrêtée. */
@HiltWorker
class AnalysisWorker @AssistedInject constructor(
    @Assisted ctx: Context,
    @Assisted params: WorkerParameters,
    private val repo: CaseRepository,
) : CoroutineWorker(ctx, params) {

    override suspend fun doWork(): Result {
        val caseId = inputData.getString(KEY_CASE) ?: return Result.failure()
        val mode = inputData.getString(KEY_MODE) ?: "approfondi"
        return try {
            val job = repo.startAnalysis(caseId, mode)
            while (true) {
                val s = repo.job(job)
                setProgress(workDataOf(KEY_PROGRESS to s.progress.toFloat(), KEY_MESSAGE to s.message))
                when (s.status) {
                    "done" -> { repo.fetchAnalysis(caseId); return Result.success() }
                    "error" -> return Result.failure(workDataOf(KEY_MESSAGE to (s.error ?: "Erreur serveur")))
                }
                delay(1500)
            }
            @Suppress("UNREACHABLE_CODE") Result.failure()
        } catch (e: Exception) {
            if (runAttemptCount < 3) Result.retry() else Result.failure(workDataOf(KEY_MESSAGE to (e.message ?: e.javaClass.simpleName)))
        }
    }

    companion object {
        const val KEY_CASE = "case"; const val KEY_MODE = "mode"; const val KEY_PROGRESS = "progress"; const val KEY_MESSAGE = "message"
        fun uniqueName(caseId: String) = "analysis-$caseId"
        fun enqueue(ctx: Context, caseId: String, mode: String) {
            val req = OneTimeWorkRequestBuilder<AnalysisWorker>()
                .setInputData(workDataOf(KEY_CASE to caseId, KEY_MODE to mode))
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 20, TimeUnit.SECONDS)
                .build()
            WorkManager.getInstance(ctx).enqueueUniqueWork(uniqueName(caseId), ExistingWorkPolicy.REPLACE, req)
        }
    }
}
