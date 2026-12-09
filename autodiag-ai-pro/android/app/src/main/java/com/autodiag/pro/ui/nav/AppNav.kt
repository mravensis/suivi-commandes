package com.autodiag.pro.ui.nav

import androidx.annotation.StringRes
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.CompareArrows
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.automirrored.filled.MenuBook
import androidx.compose.material.icons.automirrored.filled.ShowChart
import androidx.compose.material.icons.filled.AcUnit
import androidx.compose.material.icons.filled.AccountTree
import androidx.compose.material.icons.filled.Build
import androidx.compose.material.icons.filled.Chat
import androidx.compose.material.icons.filled.DirectionsCar
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material.icons.filled.Psychology
import androidx.compose.material.icons.filled.Speed
import androidx.compose.material.icons.filled.TaskAlt
import androidx.compose.material.icons.filled.UploadFile
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.NavigationDrawerItem
import androidx.compose.material3.NavigationRail
import androidx.compose.material3.NavigationRailItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.navigation.NavBackStackEntry
import androidx.navigation.NavHostController
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.autodiag.pro.R
import com.autodiag.pro.ui.screens.*
import kotlinx.coroutines.launch

/** Sections d'un dossier véhicule (les 13 écrans liés à un dossier). */
enum class CaseSection(val route: String, @StringRes val label: Int, val icon: ImageVector) {
    Dashboard("dashboard", R.string.nav_dashboard, Icons.Filled.Speed),
    Import("import", R.string.nav_import, Icons.Filled.UploadFile),
    Vehicle("vehicle", R.string.nav_vehicle, Icons.Filled.DirectionsCar),
    Dtc("dtc", R.string.nav_dtc, Icons.Filled.Warning),
    Live("live", R.string.nav_live, Icons.AutoMirrored.Filled.ShowChart),
    Freeze("freeze", R.string.nav_freeze, Icons.Filled.AcUnit),
    Systems("systems", R.string.nav_systems, Icons.Filled.AccountTree),
    Causes("causes", R.string.nav_causes, Icons.Filled.Psychology),
    Guided("guided", R.string.nav_guided, Icons.Filled.TaskAlt),
    Solutions("solutions", R.string.nav_solutions, Icons.Filled.Build),
    Sources("sources", R.string.nav_sources, Icons.AutoMirrored.Filled.MenuBook),
    Assistant("assistant", R.string.nav_assistant, Icons.Filled.Chat),
    Compare("compare", R.string.nav_compare, Icons.AutoMirrored.Filled.CompareArrows),
}

@Composable
fun AppNav(onLanguageChanged: () -> Unit) {
    val nav = rememberNavController()
    NavHost(nav, startDestination = "home") {
        composable("home") { HomeScreen(onNew = { nav.navigate("new") }, onOpen = { nav.navigate("case/$it/dashboard") },
            onHistory = { nav.navigate("history") }, onSettings = { nav.navigate("settings") }) }
        composable("new") { NewDiagnosticScreen(onBack = { nav.popBackStack() }, onCreated = { id ->
            nav.navigate("case/$id/import") { popUpTo("home") } }) }
        composable("history") { HistoryScreen(onBack = { nav.popBackStack() }, onOpen = { nav.navigate("case/$it/dashboard") }) }
        composable("settings") { SettingsScreen(onBack = { nav.popBackStack() }, onLanguageChanged = onLanguageChanged) }
        CaseSection.entries.forEach { section ->
            composable("case/{id}/${section.route}", arguments = listOf(navArgument("id") { type = NavType.StringType })) { entry ->
                CaseShell(nav, entry, section)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun CaseShell(nav: NavHostController, entry: NavBackStackEntry, section: CaseSection) {
    val id = entry.arguments?.getString("id")!!
    val wide = LocalConfiguration.current.screenWidthDp >= 840
    val drawer = rememberDrawerState(DrawerValue.Closed)
    val scope = rememberCoroutineScope()
    val go: (CaseSection) -> Unit = { s ->
        nav.navigate("case/$id/${s.route}") { launchSingleTop = true; popUpTo("case/$id/dashboard") }
        scope.launch { drawer.close() }
    }
    val content: @Composable (Modifier) -> Unit = { m ->
        val vm: CaseViewModel = hiltViewModel(entry)
        Box(m) {
            when (section) {
                CaseSection.Dashboard -> DashboardScreen(vm, go)
                CaseSection.Import -> ImportScreen(vm, onDone = { go(CaseSection.Dashboard) })
                CaseSection.Vehicle -> VehicleScreen(vm)
                CaseSection.Dtc -> DtcScreen(vm)
                CaseSection.Live -> LiveDataScreen(vm)
                CaseSection.Freeze -> FreezeFrameScreen(vm)
                CaseSection.Systems -> SystemsMapScreen(vm)
                CaseSection.Causes -> CausesScreen(vm)
                CaseSection.Guided -> GuidedScreen(hiltViewModel(entry))
                CaseSection.Solutions -> SolutionsScreen(vm)
                CaseSection.Sources -> SourcesScreen(vm)
                CaseSection.Assistant -> AssistantScreen(hiltViewModel(entry))
                CaseSection.Compare -> CompareScreen(hiltViewModel(entry), vm)
            }
        }
    }
    val scaffold: @Composable () -> Unit = {
        Scaffold(topBar = {
            TopAppBar(
                title = { Text(stringResource(section.label), maxLines = 1, overflow = TextOverflow.Ellipsis) },
                navigationIcon = {
                    Row {
                        IconButton(onClick = { if (!nav.popBackStack()) nav.navigate("home") }) { Icon(Icons.AutoMirrored.Filled.ArrowBack, null) }
                        if (!wide) IconButton(onClick = { scope.launch { drawer.open() } }) { Icon(Icons.Filled.Menu, null) }
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
            )
        }) { pad ->
            if (wide) Row(Modifier.padding(pad).fillMaxSize()) {
                NavigationRail(Modifier.verticalScroll(rememberScrollState())) {
                    CaseSection.entries.forEach { s ->
                        NavigationRailItem(selected = s == section, onClick = { go(s) }, icon = { Icon(s.icon, null) },
                            label = { Text(stringResource(s.label), maxLines = 1, style = MaterialTheme.typography.labelSmall) })
                    }
                }
                content(Modifier.weight(1f).fillMaxSize())
            } else content(Modifier.padding(pad).fillMaxSize())
        }
    }
    if (wide) scaffold() else ModalNavigationDrawer(drawerState = drawer, drawerContent = {
        ModalDrawerSheet(Modifier.verticalScroll(rememberScrollState())) {
            Text(stringResource(R.string.app_name), Modifier.padding(16.dp), style = MaterialTheme.typography.titleMedium)
            CaseSection.entries.forEach { s ->
                NavigationDrawerItem(label = { Text(stringResource(s.label)) }, selected = s == section, onClick = { go(s) },
                    icon = { Icon(s.icon, null) }, modifier = Modifier.padding(horizontal = 8.dp))
            }
        }
    }) { scaffold() }
}

