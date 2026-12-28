// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "GlassBench", platforms: [.iOS("26.0")],
    products: [.library(name: "GlassBench", targets: ["GlassBench"])],
    targets: [.target(name: "GlassBench", swiftSettings: [.swiftLanguageMode(.v5)])])
