package com.cbse10.studentexam

import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.view.ViewGroup
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import com.cbse10.studentexam.ui.theme.CBSE10StudentTheme

class MainActivity : ComponentActivity() {

  private var filePathCallback: ValueCallback<Array<Uri>>? = null
  private var isPickingFile = false
  private var webViewRef: WebView? = null
  private var connectedUrlState = mutableStateOf<String?>(null)

  private val fileChooserLauncher =
    registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
      val uris: Array<Uri>? =
        if (result.resultCode == RESULT_OK) {
          val data = result.data
          when {
            data?.clipData != null -> {
              Array(data.clipData!!.itemCount) { i -> data.clipData!!.getItemAt(i).uri }
            }
            data?.data != null -> arrayOf(data.data!!)
            else -> null
          }
        } else {
          null
        }
      filePathCallback?.onReceiveValue(uris)
      filePathCallback = null
      window.decorView.postDelayed({ isPickingFile = false }, 500)
    }

  override fun onCreate(savedInstanceState: Bundle?) {
    super.onCreate(savedInstanceState)
    enableEdgeToEdge()

    val prefs = getSharedPreferences("cbse_exam_prefs", Context.MODE_PRIVATE)
    connectedUrlState.value = prefs.getString("server_url", null)

    onBackPressedDispatcher.addCallback(
      this,
      object : OnBackPressedCallback(true) {
        override fun handleOnBackPressed() {
          val wv = webViewRef
          if (wv != null && connectedUrlState.value != null) {
            wv.evaluateJavascript(
              "(function(){ if(window.onAndroidBackPressed){ return window.onAndroidBackPressed(); } return 'allow'; })()"
            ) { res ->
              if (res?.contains("stay") == true) {
                // Proctoring keeps student inside active exam and logs strike +1
              } else if (wv.canGoBack()) {
                wv.goBack()
              } else {
                finish()
              }
            }
          } else {
            finish()
          }
        }
      },
    )

    setContent {
      CBSE10StudentTheme {
        val activeUrl = connectedUrlState.value
        Surface(
          modifier = Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing),
          color = MaterialTheme.colorScheme.background,
        ) {
          if (activeUrl == null) {
            ConnectServerScreen(
              initialUrl = prefs.getString("last_input", "") ?: "",
              onConnect = { normalizedUrl ->
                prefs.edit().putString("server_url", normalizedUrl).putString("last_input", normalizedUrl).apply()
                connectedUrlState.value = normalizedUrl
                enterImmersiveMode()
              },
            )
          } else {
            StudentExamWebView(
              examUrl = activeUrl,
              onChangeServer = {
                prefs.edit().remove("server_url").apply()
                webViewRef = null
                connectedUrlState.value = null
              },
            )
          }
        }
      }
    }
  }

  override fun onStop() {
    super.onStop()
    if (!isPickingFile && !isChangingConfigurations && connectedUrlState.value != null) {
      webViewRef?.evaluateJavascript(
        "if(window.recordAndroidProctoringStrike){ window.recordAndroidProctoringStrike('App Minimized / Switched on Android'); }",
        null,
      )
    }
  }

  private fun enterImmersiveMode() {
    val controller = WindowCompat.getInsetsController(window, window.decorView)
    controller.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
    controller.hide(WindowInsetsCompat.Type.systemBars())
  }

  @Composable
  private fun ConnectServerScreen(initialUrl: String, onConnect: (String) -> Unit) {
    var inputUrl by remember { mutableStateOf(initialUrl) }
    var errorMsg by remember { mutableStateOf<String?>(null) }

    Column(
      modifier = Modifier.fillMaxSize().padding(24.dp),
      verticalArrangement = Arrangement.Center,
      horizontalAlignment = Alignment.CenterHorizontally,
    ) {
      Text(
        text = "CBSE Class 10 Student Exam",
        fontSize = 22.sp,
        fontWeight = FontWeight.Bold,
      )
      Spacer(modifier = Modifier.height(8.dp))
      Text(
        text = "Paste the Exam Server link shared by your Teacher (works over Internet or Wi-Fi).",
        fontSize = 14.sp,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
      )
      Spacer(modifier = Modifier.height(20.dp))
      OutlinedTextField(
        value = inputUrl,
        onValueChange = {
          inputUrl = it
          errorMsg = null
        },
        label = { Text("Teacher Server URL") },
        placeholder = { Text("https://xxxx.trycloudflare.com/student") },
        singleLine = true,
        modifier = Modifier.fillMaxWidth(),
      )
      if (errorMsg != null) {
        Spacer(modifier = Modifier.height(8.dp))
        Text(text = errorMsg!!, color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
      }
      Spacer(modifier = Modifier.height(16.dp))
      Button(
        onClick = {
          val normalized = normalizeStudentUrl(inputUrl)
          if (normalized == null) {
            errorMsg = "Please enter a valid http:// or https:// link from your Teacher."
          } else {
            onConnect(normalized)
          }
        },
        modifier = Modifier.fillMaxWidth().height(50.dp),
      ) {
        Text("Open Exam Portal", fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
      }
    }
  }

  @SuppressLint("SetJavaScriptEnabled")
  @Composable
  private fun StudentExamWebView(examUrl: String, onChangeServer: () -> Unit) {
    Column(modifier = Modifier.fillMaxSize()) {
      Row(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 4.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
      ) {
        Text(
          text = "CBSE 10 Exam Mode",
          fontSize = 12.sp,
          fontWeight = FontWeight.SemiBold,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
          TextButton(onClick = { webViewRef?.reload() }) {
            Text("Reload", fontSize = 12.sp)
          }
          TextButton(
            onClick = {
              val wv = webViewRef
              if (wv != null) {
                wv.evaluateJavascript(
                  "(function(){ return (window.isExamCurrentlyActive && window.isExamCurrentlyActive()) ? 'active' : 'idle'; })()"
                ) { res ->
                  if (res?.contains("active") != true) {
                    onChangeServer()
                  }
                }
              } else {
                onChangeServer()
              }
            }
          ) {
            Text("Change Link", fontSize = 12.sp)
          }
        }
      }

      AndroidView(
        modifier = Modifier.fillMaxSize(),
        factory = { ctx ->
          WebView(ctx).apply {
            layoutParams = ViewGroup.LayoutParams(
              ViewGroup.LayoutParams.MATCH_PARENT,
              ViewGroup.LayoutParams.MATCH_PARENT,
            )
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.allowFileAccess = true
            settings.useWideViewPort = true
            settings.loadWithOverviewMode = true
            settings.mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE

            webViewClient = object : WebViewClient() {
              override fun shouldOverrideUrlLoading(
                view: WebView?,
                request: WebResourceRequest?,
              ): Boolean {
                return false
              }
            }

            webChromeClient = object : WebChromeClient() {
              override fun onShowFileChooser(
                webView: WebView?,
                filePathCallback: ValueCallback<Array<Uri>>?,
                fileChooserParams: FileChooserParams?,
              ): Boolean {
                this@MainActivity.filePathCallback?.onReceiveValue(null)
                this@MainActivity.filePathCallback = filePathCallback
                isPickingFile = true

                val intent = Intent(Intent.ACTION_GET_CONTENT).apply {
                  addCategory(Intent.CATEGORY_OPENABLE)
                  type = "application/pdf"
                }
                try {
                  fileChooserLauncher.launch(Intent.createChooser(intent, "Select Answer Sheet PDF"))
                } catch (_: Exception) {
                  this@MainActivity.filePathCallback = null
                  isPickingFile = false
                  return false
                }
                return true
              }
            }

            webViewRef = this
            loadUrl(examUrl)
          }
        },
      )
    }
  }

  private fun normalizeStudentUrl(raw: String): String? {
    var s = raw.trim()
    if (s.isEmpty()) return null
    if (!s.startsWith("http://", ignoreCase = true) && !s.startsWith("https://", ignoreCase = true)) {
      s = "https://$s"
    }
    val parsed = Uri.parse(s)
    if (parsed.host.isNullOrBlank()) return null
    val cleanBase = s.trimEnd('/')
    return if (cleanBase.endsWith("/student")) cleanBase else "$cleanBase/student"
  }
}
