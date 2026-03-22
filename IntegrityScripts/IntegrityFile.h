#ifndef IntegrityFile_H
#define IntegrityFile_H

#include <string>
#include <queue>
#include <deque>
#include <unordered_map>

using namespace std;


char findMode(std::queue<char>* chars_to_be_evaluated) {
    if ((*chars_to_be_evaluated).empty()) return '\0';

    unordered_map<char, int> freqMap;

    // Get frequencies
    while (!(*chars_to_be_evaluated).empty()) {
        freqMap[(*chars_to_be_evaluated).front()]++;
        (*chars_to_be_evaluated).pop();
    }

    // obtain character with the most frequencies
    char mode = '\0';
    int maxFreq = 0;
    for (auto const& [key, val] : freqMap) {
        if (val > maxFreq) {
            maxFreq = val;
            mode = key;
        }
    }
    //cout<<mode;
    return mode;
}


string interpretQueue(queue<string>* input_queue) {
    // cout<<"In interpret queue\n";
    if ((*input_queue).empty())
    {
        cout<<"ERROR, queue is empty.\n";
        return "";
    }

    // For some reason .size() was not working correctly, these fix always gets the correct queue size
    queue<string> queue_list;
    queue<string>* queue = &queue_list;
    int queue_size=0;
    while(!(*input_queue).empty())
    {
        (*queue).push((*input_queue).front());
        (*input_queue).pop();
        queue_size++;
    }



    string array[queue_size];
    int size_of_strings[queue_size];
    int max_value=0;
    // cout<<"Queue size: "<<queue_size<<" ";

    string final_result ="";

    for (int i=0; i<queue_size; i++)
    {
        array[i]=(*queue).front();
        // cout<<'.'<<(*queue).front()<<" "<<i<<'\n';
        size_of_strings[i]=(*queue).front().size();
        if (size_of_strings[i]>max_value)
            max_value = size_of_strings[i];
        (*queue).pop();
    }
    for (int i =0; i<max_value; i++)
    {
        std::queue<char> chars_to_be_evaluated;
        std::queue<char>* chars_to_be_evaluated_pointer = &chars_to_be_evaluated;
        for (int j = 0; j < queue_size; j++)
        {
            if(i<array[j].size())
                chars_to_be_evaluated.push(array[j][i]);
            else
                chars_to_be_evaluated.push('\0');
        }
        char result = findMode(chars_to_be_evaluated_pointer);

        final_result+=result;
    }
    // cout<<'\n';

    if (!(*queue).empty())
    {
        cout<<"ERROR, QUEUE IS NOT EMPTY.\n";
        return "";
    }

    // cout<<"Final Result String: "<<final_result<<'\n';

    // cout<<"Exit interpret queue\n";

    //string final_result(raw_results.data(), raw_results.size());

    // Find if there are any null characters at the end
    size_t pos = final_result.find('\0');

    if (pos != string::npos) {
        cout<<"Found some null chars in the string";
        final_result.erase(pos);
    }

    return final_result;

}


enum Keychars : char {
    REPETITION = 'S',
    VALUES = 'l',
    HEADER = 'U',
    EVENT1 = 'j',
    EVENT2 = '@'
};





class IntegrityFile
{
    enum State{
        START,          // Starting the state machine
        FAIL,           // The state machine failed
        SEEKING_REPETITION, // Currently looking for how many times the entries are repeated
        SEEKING_NUMBER_OF_VALUES, // Currently for how many values are written in the file
        SEEKING_HEADER, // Currently looking if the next entry is a header
        SEEKING_EVENT1,  // Currently looking if the next entry is an event1
        SEEKING_EVENT2 // Currently looking if the next entry is an event2
    };
    State state_machine = START;

    int number_of_repetitions=0;
    int number_of_values=0;

    int integrity_interval=0;
    

    deque<string> integrity_file_raw_strings;
    deque<string>* integrity_file_raw_strings_pointer= &integrity_file_raw_strings;

    queue<string> integrity_file_processed_strings;
    queue<string>* integrity_file_processed_strings_pointer= &integrity_file_processed_strings;


    
    queue<string> possible_headers;
    queue<string> possible_repetitions;
    queue<string>* possible_repetitions_pointer=&possible_repetitions;
    queue<string> possible_number_of_values;

    queue<string> possible_event;



    std::string repetitions;
    std::string number_of_values_string;
    std::string header;
    std::string event1;
    std::string event2;

    queue<string> final_events;
    queue<string>* final_events_pointer = &final_events;

    bool is_header_set=false;

    public:


    void setNumberOfRepetitions(int input_numnber_of_repetitions)
    {
        number_of_repetitions = input_numnber_of_repetitions;
    }

    void setNumberOfValues(int input_number_of_values)
    {
        number_of_values = input_number_of_values;
    }

    void setHeader(string input_header)
    {
        header = input_header;
    }

    // Set how many events in between recorded values to write integrity file
    void setIntegrityInterval(int input_integrity_interval)
    {
        integrity_interval = input_integrity_interval;
    }

    // Retreive the interval inbetween events
    int getIntegrityInterval()
    {
        return integrity_interval;
    }

    deque<string>* getIntegrityFileQueue()
    {
        return integrity_file_raw_strings_pointer;
    }

    queue<string>* getProcessedIntegrityFileQueue()
    {
        return integrity_file_processed_strings_pointer;
    }

    int getNumberOfRepetitions()
    {
        return number_of_repetitions;
    }

    int getNumberOfValues()
    {
        return number_of_values;
    }

    string getHeader()
    {
        return header;
    }

    queue<string>* getEventStrings()
    {
        return final_events_pointer;
    }

    void printStrings()
    {
        cout<<number_of_repetitions<<'\n';
        cout<<number_of_values<<'\n';
        cout<<header<<'\n';
        queue<string> events_copy = final_events;
        while (!events_copy.empty())
        {
            cout<<events_copy.front()<<'\n';
            events_copy.pop();
        }

    }

    void runStateMachine(queue<string>* lines)
    {
        if ((*lines).front().size()==0)
        {
            cout<<"WARINING string is empty, ignoring the next line";
            (*lines).pop();
            return;
        }

        std::string input = (*lines).front();
        std::string string_to_push=input.substr(1);
        // cout<<"RUNNING STATE MACHINE "<<(*lines).front()<<" || with state "<<state_machine<<"\n";

        switch(state_machine)
        {
            case State::FAIL:
                //cout<<"IN FAILED STATE\n";
                (*lines).pop();
                break;
            case State::START:
                state_machine=State::SEEKING_REPETITION;
                //cout<<"IN START";
                break;
            case State::SEEKING_REPETITION:
                
                switch(static_cast<Keychars>((*lines).front()[0]))
                {
                    case Keychars::REPETITION:
                        possible_repetitions.push(string_to_push);
                        (*lines).pop();
                        break;
                    case Keychars::VALUES:
                        repetitions=interpretQueue(possible_repetitions_pointer);
                        number_of_repetitions = stoi(repetitions);
                        // cout<<"Expected repetitions: "<<repetitions<<"\n";
                        // cout<<"Found Number of Values\n";
                        possible_number_of_values.push(string_to_push);
                        (*lines).pop();
                        state_machine=SEEKING_NUMBER_OF_VALUES;
                        break;
                    default:
                        cout<<"WARNING in SEEKING_REPETITION, char is not an expected value: "<<(*lines).front()<<"\n";
                        (*lines).pop();
                        break;
                }
                //cout<<"Exit second switch\n";
                break;
            
            case State::SEEKING_NUMBER_OF_VALUES:
                switch(static_cast<Keychars>((*lines).front()[0]))
                {
                    case Keychars::VALUES:
                        possible_number_of_values.push(string_to_push);
                        (*lines).pop();
                        break;
                    case Keychars::HEADER:
                        number_of_values_string=interpretQueue(&possible_number_of_values);
                        number_of_values = stoi(number_of_values_string);
                        // cout<<"Expected number of values: "<<number_of_values_string<<"\n";
                        // cout<<"Found headers\n";
                        possible_headers.push(string_to_push);
                        state_machine=State::SEEKING_HEADER;
                        (*lines).pop();
                        break;
                    default:
                        cout<<"WARNING in SEEKING_NUMBER_OF_VALUES, char is not an expected value: "<<(*lines).front()<<"\n";
                        (*lines).pop();
                        break;
                }
                break;
            case State::SEEKING_HEADER:
                switch(static_cast<Keychars>((*lines).front()[0]))
                {
                    // Transition found a header
                    case Keychars::HEADER:
                        //cout<<"IN HEADER";
                        possible_headers.push(string_to_push);
                        (*lines).pop();
                        break;
                    // Transition found an Event
                    case Keychars::EVENT1:
                        header=interpretQueue(&possible_headers);
                        is_header_set = true;
                        // cout<<"Expected header: "<<header<<"\n";
                        // cout<<"Found events\n";
                        //cout<<"IN SEEKING EVENTS\n";
                        possible_event.push(string_to_push);
                        (*lines).pop();
                        state_machine=State::SEEKING_EVENT1;
                        break;
                    // Transition found something unexpected
                    default:
                        cout<<"WARNING in SEEKING_HEADER, char is not an expected value: "<<(*lines).front()<<"\n";
                        (*lines).pop();
                        break;
                }
                break;

            case State::SEEKING_EVENT1:
                switch(static_cast<Keychars>((*lines).front()[0]))
                {
                    case Keychars::EVENT1:
                        possible_event.push(string_to_push);
                        (*lines).pop();
                        break;

                    case Keychars::EVENT2:
                        //cout<<"SWITCHING TO EVENT2 DUE TO STRING: "<<(*lines).front();
                        final_events.push(interpretQueue(&possible_event)); // Interpret the previous event and continue
                        // cout<<"Expected event: "<<final_events.back()<<"\n";
                        // cout<<"Found next event\n";
                        possible_event.push(string_to_push);
                        (*lines).pop();
                        state_machine=State::SEEKING_EVENT2;
                        break;

                    default:
                        cout<<"WARNING in SEEKING_EVENT1, char is not an expected value: "<<(*lines).front()<<"\n";
                        (*lines).pop();
                        break;

                }
                break;
            case State::SEEKING_EVENT2:
                //cout<<" IN SEEKING EVENT2 ";
                switch(static_cast<Keychars>((*lines).front()[0]))
                {
                    case Keychars::EVENT2:
                        possible_event.push(string_to_push);
                        (*lines).pop();
                        break;

                    case Keychars::EVENT1:
                        final_events.push(interpretQueue(&possible_event)); // Interpret the previous event and continue
                        // cout<<"Expected event: "<<final_events.back()<<"\n";
                        // cout<<"Found next event\n";
                        possible_event.push(string_to_push);
                        (*lines).pop();
                        state_machine=State::SEEKING_EVENT1;
                        break;

                    default:
                        cout<<"WARNING in SEEKING_EVENT2, char is not an expected value: "<<(*lines).front()<<"\n";
                        (*lines).pop();
                        break;
                //cout<<"IN SEEKING EVENTS\n";

                }
                break;

            default:
                cout<<"WARNING in state machine\n";
                (*lines).pop();
                break;

        }
        // If the header is not set, set it here

        // If there is a remaining event, interpret it
        if ((*lines).empty())
        {
            if(!is_header_set)
            {
                header=interpretQueue(&possible_headers);
            }
            if(!possible_event.empty())
            {
                final_events.push(interpretQueue(&possible_event));
            }
            
        }

            
        //cout<<"Exiting switch with: "<<state_machine<<'\n';
    }



};



void combineCharAndString(char current_char, IntegrityFile* integrity_file_pointer,char ending_char='\n')
{
    string current_string = "";
    for (int i = 0; i<integrity_file_pointer->getNumberOfRepetitions(); i++)
    {
        current_string = "";
        current_string+=current_char+integrity_file_pointer->getIntegrityFileQueue()->front()+ending_char;
        integrity_file_pointer->getProcessedIntegrityFileQueue()->push(current_string);
    }
}


void createIntegrityStrings(IntegrityFile* integrity_file_pointer)
{

    int level_of_redundancy = integrity_file_pointer->getNumberOfRepetitions();

    //Keychars key_chars = ;
    char current_char = static_cast<char>(Keychars::REPETITION);

    // Write the number of repetitions
    combineCharAndString(current_char,integrity_file_pointer);
    integrity_file_pointer->getIntegrityFileQueue()->pop_front();

    // Write the number of values
    current_char = static_cast<char>(Keychars::VALUES);
    combineCharAndString(current_char,integrity_file_pointer);
    integrity_file_pointer->getIntegrityFileQueue()->pop_front();

    // Write the headers
    current_char = static_cast<char>(Keychars::HEADER);
    combineCharAndString(current_char,integrity_file_pointer);
    integrity_file_pointer->getIntegrityFileQueue()->pop_front();

    
    // Write the events
    current_char = static_cast<char>(Keychars::EVENT1);
    while(!integrity_file_pointer->getIntegrityFileQueue()->empty())
    {

        combineCharAndString(current_char,integrity_file_pointer);
        integrity_file_pointer->getIntegrityFileQueue()->pop_front();
        if (current_char==(static_cast<char>(Keychars::EVENT1)))
            current_char=static_cast<char>(Keychars::EVENT2);
        else
            current_char=(static_cast<char>(Keychars::EVENT1));
    }

}

void interpretIntegrityFile(IntegrityFile* integrity_file_pointer,queue<string>* integrity_string_pointer, int* integrity_counter_pointer)
{
    //cout<<"\n";
    
    while(!(*integrity_string_pointer).empty())
    {
        (*integrity_file_pointer).runStateMachine(integrity_string_pointer);

    }
    //cout<<"Final check of all strings\n";
    //(*integrity_file_pointer).printStrings();
}



/*
    unordered_map<std::string, int> freqMap;
    
    // Count frequencies
    while (!queue.empty()) {
        freqMap[queue.front()]++;
        queue.pop();
    }

    string mode = "";
    int maxFreq = 0;

    // Find the maximum frequency
    for (auto const& [key, val] : freqMap) {
        if (val > maxFreq) {
            maxFreq = val;
            mode = key;
        }
    }
    return mode;
    */

#endif