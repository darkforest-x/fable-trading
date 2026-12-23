"""Generates deterministic SpikeDesktop.xcodeproj for macOS (run from SpikeDesktop/).

Uses Xcode synchronized folder groups so adding Swift files under SpikeDesktop/
and SpikeDesktopTests/ requires no manual project edits, and embeds the shared
coin artwork folder (../../mobile/src/assets/coins).
"""
import hashlib
from pathlib import Path


def oid(name: str) -> str:
    return hashlib.md5(f"spike-desktop:{name}".encode()).hexdigest()[:24].upper()


KEYS = [
    "proj", "grpRoot", "grpApp", "grpTests", "grpProducts", "refApp", "refTests",
    "refCoins", "bfCoins", "tgtApp", "tgtTests", "fwApp", "fwTests",
    "resApp", "resTests", "srcApp", "srcTests", "depTests", "proxyTests",
    "cfgPD", "cfgPR", "cfgAD", "cfgAR", "cfgTD", "cfgTR",
    "listP", "listA", "listT",
]
I = {k: oid(k) for k in KEYS}
T = "\t\t\t\t"
VERSION, BUILD = "1.3.10", "14"


def lines(*xs: str) -> str:
    return "".join(f"{T}{x}\n" for x in xs)


common = lines(
    "ALWAYS_SEARCH_USER_PATHS = NO;",
    "CLANG_ENABLE_MODULES = YES;",
    "CLANG_ENABLE_OBJC_ARC = YES;",
    "ENABLE_STRICT_OBJC_MSGSEND = YES;",
    "GCC_C_LANGUAGE_STANDARD = gnu17;",
    "LOCALIZATION_PREFERS_STRING_CATALOGS = YES;",
    "MACOSX_DEPLOYMENT_TARGET = 15.0;",
    "SDKROOT = macosx;",
    "SWIFT_VERSION = 5.0;",
)

app = lines(
    "ASSETCATALOG_COMPILER_APPICON_NAME = AppIcon;",
    "ASSETCATALOG_COMPILER_GLOBAL_ACCENT_COLOR_NAME = AccentColor;",
    'CODE_SIGN_ENTITLEMENTS = "SpikeDesktop.entitlements";',
    'CODE_SIGN_IDENTITY = "-";',
    "CODE_SIGN_STYLE = Manual;",
    f"CURRENT_PROJECT_VERSION = {BUILD};",
    "ENABLE_HARDENED_RUNTIME = NO;",
    "GENERATE_INFOPLIST_FILE = YES;",
    'INFOPLIST_FILE = "SpikeDesktop-Info.plist";',
    'INFOPLIST_KEY_CFBundleDisplayName = "SPIKE 看盘";',
    'INFOPLIST_KEY_LSApplicationCategoryType = "public.app-category.finance";',
    'LD_RUNPATH_SEARCH_PATHS = "$(inherited) @executable_path/../Frameworks";',
    f"MARKETING_VERSION = {VERSION};",
    'PRODUCT_BUNDLE_IDENTIFIER = "com.spike.desktop";',
    'PRODUCT_MODULE_NAME = "SpikeDesktop";',
    'PRODUCT_NAME = "SPIKE";',
    "SWIFT_EMIT_LOC_STRINGS = YES;",
)

app_d = app + lines(
    'SWIFT_ACTIVE_COMPILATION_CONDITIONS = "DEBUG $(inherited)";',
    'SWIFT_OPTIMIZATION_LEVEL = "-Onone";',
)
app_r = app + lines('SWIFT_OPTIMIZATION_LEVEL = "-O";')

test = lines(
    'BUNDLE_LOADER = "$(TEST_HOST)";',
    'CODE_SIGN_IDENTITY = "-";',
    "CODE_SIGN_STYLE = Manual;",
    "GENERATE_INFOPLIST_FILE = YES;",
    'PRODUCT_BUNDLE_IDENTIFIER = "com.spike.desktop.tests";',
    'PRODUCT_NAME = "$(TARGET_NAME)";',
    'TEST_HOST = "$(BUILT_PRODUCTS_DIR)/SPIKE.app/Contents/MacOS/SPIKE";',
)

proj_d = common + lines(
    "DEBUG_INFORMATION_FORMAT = dwarf;",
    "ENABLE_TESTABILITY = YES;",
    "ONLY_ACTIVE_ARCH = YES;",
)
proj_r = common + lines(
    "ARCHS = arm64;",
    "ONLY_ACTIVE_ARCH = NO;",
    'DEBUG_INFORMATION_FORMAT = "dwarf-with-dsym";',
    "VALIDATE_PRODUCT = YES;",
)


def cfg(key: str, name: str, body: str) -> str:
    return (
        f"\t\t{I[key]} /* {name} */ = {{\n"
        "\t\t\tisa = XCBuildConfiguration;\n"
        f"\t\t\tbuildSettings = {{\n{body}\t\t\t}};\n"
        f"\t\t\tname = {name};\n"
        "\t\t};\n"
    )


out = [
    "// !$*UTF8*$!\n{\n\tarchiveVersion = 1;\n\tclasses = {\n\t};\n\tobjectVersion = 77;\n\tobjects = {\n\n",
    f"\t\t{I['bfCoins']} /* coins in Resources */ = {{isa = PBXBuildFile; fileRef = {I['refCoins']} /* coins */; }};\n",
    f"\t\t{I['proxyTests']} = {{isa = PBXContainerItemProxy; containerPortal = {I['proj']}; proxyType = 1; remoteGlobalIDString = {I['tgtApp']}; remoteInfo = SpikeDesktop; }};\n",
    f"\t\t{I['refApp']} /* SPIKE.app */ = {{isa = PBXFileReference; explicitFileType = wrapper.application; includeInIndex = 0; path = SPIKE.app; sourceTree = BUILT_PRODUCTS_DIR; }};\n",
    f"\t\t{I['refTests']} /* SpikeDesktopTests.xctest */ = {{isa = PBXFileReference; explicitFileType = wrapper.cfbundle; includeInIndex = 0; path = SpikeDesktopTests.xctest; sourceTree = BUILT_PRODUCTS_DIR; }};\n",
    f"\t\t{I['refCoins']} /* coins */ = {{isa = PBXFileReference; lastKnownFileType = folder; name = coins; path = ../../mobile/src/assets/coins; sourceTree = SOURCE_ROOT; }};\n",
    f"\t\t{I['grpApp']} /* SpikeDesktop */ = {{isa = PBXFileSystemSynchronizedRootGroup; path = SpikeDesktop; sourceTree = \"<group>\"; }};\n",
    f"\t\t{I['grpTests']} /* SpikeDesktopTests */ = {{isa = PBXFileSystemSynchronizedRootGroup; path = SpikeDesktopTests; sourceTree = \"<group>\"; }};\n",
    f"\t\t{I['fwApp']} /* Frameworks */ = {{isa = PBXFrameworksBuildPhase; buildActionMask = 2147483647; files = (); runOnlyForDeploymentPostprocessing = 0; }};\n",
    f"\t\t{I['fwTests']} /* Frameworks */ = {{isa = PBXFrameworksBuildPhase; buildActionMask = 2147483647; files = (); runOnlyForDeploymentPostprocessing = 0; }};\n",
    f"\t\t{I['grpRoot']} = {{isa = PBXGroup; children = ({I['grpApp']}, {I['grpTests']}, {I['refCoins']}, {I['grpProducts']}); sourceTree = \"<group>\"; }};\n",
    f"\t\t{I['grpProducts']} /* Products */ = {{isa = PBXGroup; children = ({I['refApp']}, {I['refTests']}); name = Products; sourceTree = \"<group>\"; }};\n",
    (
        f"\t\t{I['tgtApp']} /* SpikeDesktop */ = {{isa = PBXNativeTarget; buildConfigurationList = {I['listA']}; "
        f"buildPhases = ({I['srcApp']}, {I['fwApp']}, {I['resApp']}); buildRules = (); dependencies = (); "
        f"fileSystemSynchronizedGroups = ({I['grpApp']}); name = SpikeDesktop; packageProductDependencies = (); "
        f"productName = SPIKE; productReference = {I['refApp']}; "
        f'productType = "com.apple.product-type.application"; }};\n'
    ),
    (
        f"\t\t{I['tgtTests']} /* SpikeDesktopTests */ = {{isa = PBXNativeTarget; buildConfigurationList = {I['listT']}; "
        f"buildPhases = ({I['srcTests']}, {I['fwTests']}, {I['resTests']}); buildRules = (); "
        f"dependencies = ({I['depTests']}); fileSystemSynchronizedGroups = ({I['grpTests']}); "
        f"name = SpikeDesktopTests; packageProductDependencies = (); productName = SpikeDesktopTests; "
        f"productReference = {I['refTests']}; productType = \"com.apple.product-type.bundle.unit-test\"; }};\n"
    ),
    (
        f"\t\t{I['proj']} /* Project object */ = {{isa = PBXProject; attributes = {{BuildIndependentTargetsInParallel = 1; "
        f"LastSwiftUpdateCheck = 2600; LastUpgradeCheck = 2600; TargetAttributes = {{{I['tgtApp']} = {{CreatedOnToolsVersion = 26.0; }}; "
        f"{I['tgtTests']} = {{CreatedOnToolsVersion = 26.0; TestTargetID = {I['tgtApp']}; }}; }}; }}; "
        f"buildConfigurationList = {I['listP']}; developmentRegion = \"zh-Hans\"; hasScannedForEncodings = 0; "
        f"knownRegions = (en, Base, \"zh-Hans\"); mainGroup = {I['grpRoot']}; minimizedProjectReferenceProxies = 1; "
        f"preferredProjectObjectVersion = 77; productRefGroup = {I['grpProducts']}; projectDirPath = \"\"; projectRoot = \"\"; "
        f"targets = ({I['tgtApp']}, {I['tgtTests']}); }};\n"
    ),
    f"\t\t{I['resApp']} /* Resources */ = {{isa = PBXResourcesBuildPhase; buildActionMask = 2147483647; files = ({I['bfCoins']}); runOnlyForDeploymentPostprocessing = 0; }};\n",
    f"\t\t{I['resTests']} /* Resources */ = {{isa = PBXResourcesBuildPhase; buildActionMask = 2147483647; files = (); runOnlyForDeploymentPostprocessing = 0; }};\n",
    f"\t\t{I['srcApp']} /* Sources */ = {{isa = PBXSourcesBuildPhase; buildActionMask = 2147483647; files = (); runOnlyForDeploymentPostprocessing = 0; }};\n",
    f"\t\t{I['srcTests']} /* Sources */ = {{isa = PBXSourcesBuildPhase; buildActionMask = 2147483647; files = (); runOnlyForDeploymentPostprocessing = 0; }};\n",
    f"\t\t{I['depTests']} = {{isa = PBXTargetDependency; target = {I['tgtApp']}; targetProxy = {I['proxyTests']}; }};\n",
    cfg("cfgPD", "Debug", proj_d),
    cfg("cfgPR", "Release", proj_r),
    cfg("cfgAD", "Debug", app_d),
    cfg("cfgAR", "Release", app_r),
    cfg("cfgTD", "Debug", test),
    cfg("cfgTR", "Release", test),
    f"\t\t{I['listP']} = {{isa = XCConfigurationList; buildConfigurations = ({I['cfgPD']}, {I['cfgPR']}); defaultConfigurationIsVisible = 0; defaultConfigurationName = Release; }};\n",
    f"\t\t{I['listA']} = {{isa = XCConfigurationList; buildConfigurations = ({I['cfgAD']}, {I['cfgAR']}); defaultConfigurationIsVisible = 0; defaultConfigurationName = Release; }};\n",
    f"\t\t{I['listT']} = {{isa = XCConfigurationList; buildConfigurations = ({I['cfgTD']}, {I['cfgTR']}); defaultConfigurationIsVisible = 0; defaultConfigurationName = Release; }};\n",
    f"\t}};\n\trootObject = {I['proj']} /* Project object */;\n}}\n",
]

proj_dir = Path(__file__).resolve().parent / "SpikeDesktop.xcodeproj"
proj_dir.mkdir(exist_ok=True)
(proj_dir / "project.pbxproj").write_text("".join(out), encoding="utf-8")

schemes_dir = proj_dir / "xcshareddata" / "xcschemes"
schemes_dir.mkdir(parents=True, exist_ok=True)
scheme = f"""<?xml version="1.0" encoding="UTF-8"?>
<Scheme LastUpgradeVersion = "2600" version = "1.7">
   <BuildAction parallelizeBuildables = "YES" buildImplicitDependencies = "YES">
      <BuildActionEntries>
         <BuildActionEntry buildForTesting = "YES" buildForRunning = "YES" buildForProfiling = "YES" buildForArchiving = "YES" buildForAnalyzing = "YES">
            <BuildableReference BuildableIdentifier = "primary" BlueprintIdentifier = "{I['tgtApp']}" BuildableName = "SPIKE.app" BlueprintName = "SpikeDesktop" ReferencedContainer = "container:SpikeDesktop.xcodeproj"/>
         </BuildActionEntry>
      </BuildActionEntries>
   </BuildAction>
   <TestAction buildConfiguration = "Debug" selectedDebuggerIdentifier = "Xcode.DebuggerFoundation.Debugger.LLDB" selectedLauncherIdentifier = "Xcode.DebuggerFoundation.Launcher.LLDB" shouldUseLaunchSchemeArgsEnv = "YES">
      <Testables>
         <TestableReference skipped = "NO">
            <BuildableReference BuildableIdentifier = "primary" BlueprintIdentifier = "{I['tgtTests']}" BuildableName = "SpikeDesktopTests.xctest" BlueprintName = "SpikeDesktopTests" ReferencedContainer = "container:SpikeDesktop.xcodeproj"/>
         </TestableReference>
      </Testables>
   </TestAction>
   <LaunchAction buildConfiguration = "Debug" selectedDebuggerIdentifier = "Xcode.DebuggerFoundation.Debugger.LLDB" selectedLauncherIdentifier = "Xcode.DebuggerFoundation.Launcher.LLDB" launchStyle = "0" useCustomWorkingDirectory = "NO" ignoresPersistentStateOnLaunch = "NO" debugDocumentVersioning = "YES" allowLocationSimulation = "YES">
      <BuildableProductRunnable runnableDebuggingMode = "0">
         <BuildableReference BuildableIdentifier = "primary" BlueprintIdentifier = "{I['tgtApp']}" BuildableName = "SPIKE.app" BlueprintName = "SpikeDesktop" ReferencedContainer = "container:SpikeDesktop.xcodeproj"/>
      </BuildableProductRunnable>
   </LaunchAction>
</Scheme>
"""
(schemes_dir / "SpikeDesktop.xcscheme").write_text(scheme, encoding="utf-8")
print("Generated", proj_dir)
