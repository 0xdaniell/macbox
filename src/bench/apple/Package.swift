// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "MacBoxProbe",
    platforms: [.macOS(.v13), .iOS(.v16)],
    products: [.library(name: "DocumentIndex", targets: ["DocumentIndex"])],
    targets: [
        .target(name: "DocumentIndex"),
        .executableTarget(name: "MacBoxProbe", dependencies: ["DocumentIndex"]),
        .testTarget(name: "DocumentIndexTests", dependencies: ["DocumentIndex"])
    ]
)
