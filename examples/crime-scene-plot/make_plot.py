"""Crime-scene Matplotlib script demonstrating classic pre-submission visual hazards."""

import matplotlib.pyplot as plt


def render_crime_scene() -> None:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 6.0))

    models = ["Base", "Ours"]
    ax1.bar(models, [84.1, 89.3], color=["red", "green"])
    ax1.set_ylabel("Accuracy")
    ax1.set_ylim(80, 95)

    ax2.bar(models, [78.4, 92.1], color=["red", "green"])
    ax2.set_ylabel("Accuracy")
    ax2.set_ylim(50, 100)

    plt.imshow([[0.1, 0.5], [0.8, 1.0]], cmap="jet")
    plt.xlabel("Model", fontsize=9)
    plt.legend(["Baseline", "Ours"], loc="center", fontsize=8)
    plt.savefig("crime_scene_out.png", dpi=72)


if __name__ == "__main__":
    render_crime_scene()
