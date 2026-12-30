package com.sutliff.pocket.ui

import androidx.compose.runtime.Composable
import androidx.navigation.NavHostController
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.sutliff.pocket.triggers.TriggerSource
import com.sutliff.pocket.ui.screens.ChatScreen
import com.sutliff.pocket.ui.screens.ConfigImportSettingsScreen
import com.sutliff.pocket.ui.screens.InferenceSettingsScreen
import com.sutliff.pocket.ui.screens.InvocationsScreen
import com.sutliff.pocket.ui.screens.PermissionsSettingsScreen
import com.sutliff.pocket.ui.screens.RemoteAgentsSettingsScreen
import com.sutliff.pocket.ui.screens.SettingsScreen
import com.sutliff.pocket.ui.screens.TelemetrySettingsScreen
import com.sutliff.pocket.ui.screens.TriggerEditScreen
import com.sutliff.pocket.ui.screens.TriggersScreen
import com.sutliff.pocket.ui.screens.WhatsNewScreen

sealed class Screen(val route: String) {
    object Chat : Screen("chat")
    object Settings : Screen("settings")
    object SettingsInference : Screen("settings/inference")
    object SettingsAgents : Screen("settings/agents")
    object SettingsPermissions : Screen("settings/permissions")
    object SettingsTelemetry : Screen("settings/telemetry")
    object SettingsImport : Screen("settings/import")
    object Triggers : Screen("settings/triggers")
    object Invocations : Screen("settings/invocations")
    object WhatsNew : Screen("settings/whatsnew")

    /**
     * Add/edit one rule. [ruleId] empty = add a new rule of [source].
     * Both are optional segments so "triggers/edit/new/sms" is one route.
     */
    object TriggerEdit : Screen("settings/triggers/edit?ruleId={ruleId}&source={source}") {
        fun routeFor(ruleId: String? = null, source: TriggerSource? = null): String =
            "settings/triggers/edit?ruleId=${ruleId.orEmpty()}&source=${source?.key.orEmpty()}"
    }
}

@Composable
fun AppNavigation(navController: NavHostController = rememberNavController()) {
    NavHost(navController = navController, startDestination = Screen.Chat.route) {
        composable(Screen.Chat.route) {
            ChatScreen(onNavigateToSettings = { navController.navigate(Screen.Settings.route) })
        }

        composable(Screen.Settings.route) {
            SettingsScreen(
                onNavigateBack = { navController.popBackStack() },
                onNavigateToInference = { navController.navigate(Screen.SettingsInference.route) },
                onNavigateToAgents = { navController.navigate(Screen.SettingsAgents.route) },
                onNavigateToPermissions = { navController.navigate(Screen.SettingsPermissions.route) },
                onNavigateToTriggers = { navController.navigate(Screen.Triggers.route) },
                onNavigateToInvocations = { navController.navigate(Screen.Invocations.route) },
                onNavigateToTelemetry = { navController.navigate(Screen.SettingsTelemetry.route) },
                onNavigateToImport = { navController.navigate(Screen.SettingsImport.route) },
                onNavigateToWhatsNew = { navController.navigate(Screen.WhatsNew.route) }
            )
        }

        composable(Screen.SettingsInference.route) { InferenceSettingsScreen(onNavigateBack = { navController.popBackStack() }) }
        composable(Screen.SettingsAgents.route) { RemoteAgentsSettingsScreen(onNavigateBack = { navController.popBackStack() }) }
        composable(Screen.SettingsPermissions.route) { PermissionsSettingsScreen(onNavigateBack = { navController.popBackStack() }) }
        composable(Screen.SettingsTelemetry.route) { TelemetrySettingsScreen(onNavigateBack = { navController.popBackStack() }) }
        composable(Screen.SettingsImport.route) { ConfigImportSettingsScreen(onNavigateBack = { navController.popBackStack() }) }

        composable(Screen.Triggers.route) {
            TriggersScreen(
                onNavigateBack = { navController.popBackStack() },
                onAddRule = { source -> navController.navigate(Screen.TriggerEdit.routeFor(source = source)) },
                onEditRule = { id -> navController.navigate(Screen.TriggerEdit.routeFor(ruleId = id)) }
            )
        }

        composable(Screen.Invocations.route) { InvocationsScreen(onNavigateBack = { navController.popBackStack() }) }
        composable(Screen.WhatsNew.route) { WhatsNewScreen(onNavigateBack = { navController.popBackStack() }) }

        composable(
            route = Screen.TriggerEdit.route,
            arguments = listOf(
                navArgument("ruleId") { type = NavType.StringType; defaultValue = "" },
                navArgument("source") { type = NavType.StringType; defaultValue = "" }
            )
        ) { entry ->
            val ruleId = entry.arguments?.getString("ruleId")?.takeIf { it.isNotBlank() }
            val source = entry.arguments?.getString("source")?.takeIf { it.isNotBlank() }?.let { TriggerSource.fromKey(it) }
            TriggerEditScreen(
                ruleId = ruleId,
                newSource = source,
                onNavigateBack = { navController.popBackStack() }
            )
        }
    }
}
