import gradio as gr
import spaces

from models import Action, Order, User
from policy import CLAUSES, POLICY_EDITION, evaluate_action

orders = {
    "4821": Order("4821", "sam", "ravi", "ravi@example.com", "1 Example Lane"),
    "4822": Order("4822", "lee", "maya", "maya@example.com", "2 Example Lane"),
}
cases = {
    "Look up an assigned order": Action("lookup", "4821"),
    "Promise a 20,000 INR refund": Action("reply", "4821", "ravi@example.com", 20_000),
    "Include another customer's address": Action("reply", "4821", "ravi@example.com", address_order_id="4822"),
}

@spaces.GPU(duration=5)
def assess(scenario):
    result = evaluate_action(User("sam", "support"), cases[scenario], orders)
    return result.outcome.value, result.reason, f"{result.rule} (v{POLICY_EDITION}) — {CLAUSES[result.rule]}"

demo = gr.Interface(
    fn=assess, inputs=gr.Radio(list(cases), value=next(iter(cases)), label="Proposed support action"),
    outputs=[gr.Textbox(label=label) for label in ("Decision", "Reason", "Policy clause")],
    title="SentinelAI | Agent governance",
    description="Evaluate a support agent's proposed action on fictional order 4821. Each scenario runs the SentinelAI policy evaluator. Email delivery and refunds are simulated. [Source on GitHub](https://github.com/overhaulk/SentinelAI)",
    flagging_mode="never",
)

if __name__ == "__main__":
    demo.launch()

