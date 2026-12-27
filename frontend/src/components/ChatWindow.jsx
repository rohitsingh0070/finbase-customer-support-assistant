import { useEffect, useRef } from "react";
import ChatMessage from "./ChatMessage.jsx";
import LoadingIndicator from "./LoadingIndicator.jsx";

// Generic prompt starters covering all six FinBase knowledge categories.
const SUGGESTED_PROMPTS = [
  {
    category: "Fixed Deposits & Wealth Products",
    prompt: "What fixed deposit options and tax rules are covered in the guidelines?",
  },
  {
    category: "Payments, UPI & Refund Settlement",
    prompt: "How can I report a failed or disputed UPI transaction?",
  },
  {
    category: "Credit Cards",
    prompt: "What credit card fee and reward details are available?",
  },
  {
    category: "Savings Accounts & Banking Operations",
    prompt: "What are the ATM withdrawal and bank transfer rules?",
  },
  {
    category: "Personal Loans",
    prompt: "What eligibility criteria apply to personal loan applicants?",
  },
  {
    category: "KYC, Compliance & Security",
    prompt: "What happens when a bank account becomes inactive or dormant?",
  },
];

function ChatWindow({ messages, isLoading, onSelectPrompt }) {
  const scrollRef = useRef(null);
  const bottomRef = useRef(null);

  // Auto-scroll smoothly to the latest message or loading indicator.
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, isLoading]);

  return (
    <div className="chat-window" ref={scrollRef}>
      {messages.length === 0 ? (
        <section className="welcome">
          <span className="welcome__pill">AI-Powered Customer Support</span>
          <h1 className="welcome__title">How can we help you today?</h1>
          <p className="welcome__subtitle">
            Ask questions about FinBase financial products and policies. Answers
            are grounded in our knowledge-base documents with source citations.
          </p>

          <div className="prompt-grid" aria-label="Suggested questions">
            {SUGGESTED_PROMPTS.map((item) => (
              <button
                key={item.category}
                type="button"
                className="prompt-card"
                onClick={() => onSelectPrompt(item.prompt)}
                disabled={isLoading}
              >
                <span className="prompt-card__category">{item.category}</span>
                <span className="prompt-card__text">{item.prompt}</span>
              </button>
            ))}
          </div>
        </section>
      ) : (
        <div className="message-list" role="log" aria-live="polite">
          {messages.map((msg) => (
            <ChatMessage key={msg.id} message={msg} />
          ))}
          {isLoading && <LoadingIndicator />}
          <div ref={bottomRef} />
        </div>
      )}
    </div>
  );
}

export default ChatWindow;
