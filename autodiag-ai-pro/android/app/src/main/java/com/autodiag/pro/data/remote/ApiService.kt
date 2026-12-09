package com.autodiag.pro.data.remote

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import okhttp3.MultipartBody
import okhttp3.RequestBody
import okhttp3.ResponseBody
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.Multipart
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Part
import retrofit2.http.Path
import retrofit2.http.Query
import retrofit2.http.Streaming

@Serializable data class CaseIn(val title: String)
@Serializable data class AnalyzeIn(val mode: String, val resume: Boolean = true)
@Serializable data class ChatIn(val question: String)
@Serializable data class JobRef(val job_id: String)
@Serializable data class JobStatus(val id: String, val status: String, val progress: Double, val message: String, val error: String? = null)
@Serializable data class MeasureIn(
    val value: Double? = null, val unit: String = "", val observation: String = "",
    val reference: JsonObject? = null, val technician_verdict: String? = null,
)
@Serializable data class GarageIn(val name: String? = null, val phone: String? = null, val email: String? = null, val address: String? = null)

/** API REST du backend AutoDiag AI Pro (voir backend/app/main.py). Les réponses riches sont
 *  conservées en JsonObject : le backend est la source de vérité du schéma. */
interface ApiService {
    @GET("v1/health") suspend fun health(): JsonObject
    @POST("v1/cases") suspend fun createCase(@Body body: CaseIn): JsonObject
    @GET("v1/cases") suspend fun listCases(): List<JsonObject>
    @GET("v1/cases/{id}") suspend fun getCase(@Path("id") id: String): JsonObject
    @DELETE("v1/cases/{id}") suspend fun deleteCase(@Path("id") id: String): JsonObject
    @Multipart @POST("v1/cases/{id}/documents")
    suspend fun upload(@Path("id") id: String, @Part files: List<MultipartBody.Part>, @Part("phase") phase: RequestBody): JsonObject
    @GET("v1/cases/{id}/documents/{doc}") suspend fun document(@Path("id") id: String, @Path("doc") doc: String): JsonObject
    @GET("v1/cases/{id}/vehicle") suspend fun vehicle(@Path("id") id: String): JsonElement
    @POST("v1/cases/{id}/analyze") suspend fun analyze(@Path("id") id: String, @Body body: AnalyzeIn): JobRef
    @GET("v1/jobs/{id}") suspend fun job(@Path("id") id: String): JobStatus
    @GET("v1/cases/{id}/analysis") suspend fun analysis(@Path("id") id: String): JsonObject
    @POST("v1/cases/{id}/chat") suspend fun chat(@Path("id") id: String, @Body body: ChatIn): JsonObject
    @POST("v1/cases/{id}/guided") suspend fun guidedStart(@Path("id") id: String): JsonObject
    @POST("v1/guided/{sid}/steps/{step}") suspend fun guidedMeasure(@Path("sid") sid: String, @Path("step") step: String, @Body body: MeasureIn): JsonObject
    @GET("v1/cases/{id}/compare") suspend fun compare(@Path("id") id: String): JsonObject
    @PUT("v1/garage") suspend fun garage(@Body body: GarageIn): JsonObject
    @Streaming @GET("v1/cases/{id}/report.pdf") suspend fun report(@Path("id") id: String, @Query("version") version: String): ResponseBody
    @GET("v1/usage") suspend fun usage(): JsonObject
}
