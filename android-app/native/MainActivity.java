package io.github.ahcrazy20tech.porsa;

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

// Copied over the generated MainActivity by scripts/build_apk.sh.
public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(UpdaterPlugin.class);   // must come before super.onCreate
        super.onCreate(savedInstanceState);
    }
}
