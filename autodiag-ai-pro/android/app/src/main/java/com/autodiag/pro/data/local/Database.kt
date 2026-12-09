package com.autodiag.pro.data.local

import android.content.Context
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.components.SingletonComponent
import kotlinx.coroutines.flow.Flow
import javax.inject.Singleton

/** Copie locale des dossiers pour la consultation hors connexion (JSON produit par le moteur embarqué). */
@Entity(tableName = "cases")
data class CaseEntity(
    @PrimaryKey val id: String,
    val title: String,
    val vehicleLabel: String?,
    val caseJson: String?,
    val analysisJson: String?,
    val updatedAt: Long,
)

@Entity(tableName = "documents", primaryKeys = ["caseId", "docId"])
data class DocumentEntity(val caseId: String, val docId: String, val json: String)

@Entity(tableName = "chat")
data class ChatEntity(@PrimaryKey(autoGenerate = true) val id: Long = 0, val caseId: String, val role: String, val json: String, val at: Long)

@Dao
interface CaseDao {
    @Query("SELECT * FROM cases ORDER BY updatedAt DESC") fun observeAll(): Flow<List<CaseEntity>>
    @Query("SELECT * FROM cases WHERE id = :id") suspend fun get(id: String): CaseEntity?
    @Insert(onConflict = OnConflictStrategy.REPLACE) suspend fun upsert(c: CaseEntity)
    @Query("DELETE FROM cases WHERE id = :id") suspend fun delete(id: String)
    @Insert(onConflict = OnConflictStrategy.REPLACE) suspend fun upsertDoc(d: DocumentEntity)
    @Query("SELECT * FROM documents WHERE caseId = :caseId") suspend fun docs(caseId: String): List<DocumentEntity>
    @Query("DELETE FROM documents WHERE caseId = :caseId") suspend fun deleteDocs(caseId: String)
    @Insert suspend fun addChat(c: ChatEntity)
    @Query("SELECT * FROM chat WHERE caseId = :caseId ORDER BY at") fun chat(caseId: String): Flow<List<ChatEntity>>
    @Query("SELECT * FROM chat WHERE caseId = :caseId ORDER BY at") suspend fun chatOnce(caseId: String): List<ChatEntity>
    @Query("DELETE FROM chat WHERE caseId = :caseId") suspend fun deleteChat(caseId: String)
}

@Database(entities = [CaseEntity::class, DocumentEntity::class, ChatEntity::class], version = 1, exportSchema = false)
abstract class AppDatabase : RoomDatabase() { abstract fun cases(): CaseDao }

@Module
@InstallIn(SingletonComponent::class)
object DbModule {
    @Provides @Singleton
    fun db(@ApplicationContext ctx: Context): AppDatabase = Room.databaseBuilder(ctx, AppDatabase::class.java, "autodiag.db").build()
    @Provides fun dao(db: AppDatabase): CaseDao = db.cases()
}
